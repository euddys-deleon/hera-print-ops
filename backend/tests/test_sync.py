"""Sincronización de solicitudes con una herramienta externa simulada."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.config import get_settings
from app.db import SessionLocal
from app.models import RequestSyncConfig, Role
from app.services import request_sync as rs

TOKEN = "token-del-programador-para-pruebas-123456"


class Herramienta:
    """API REST falsa con una lista de pedidos y un PATCH de estado."""

    def __init__(self):
        self.items = [
            {"id": "A-1", "estado": "nuevo", "tipo": "impresion_3d", "titulo": "Engranaje", "cant": "3",
             "color": "Rojo", "cliente": {"nombre": "Luis Gómez"}},
            {"id": "A-2", "estado": "nuevo", "tipo": "corte_laser", "titulo": "Letrero"},
            {"id": "A-3", "estado": "cerrado", "tipo": "impresion_3d", "titulo": "Viejo"},
        ]
        self.patches: list[tuple[str, dict]] = []
        self.fail_patch = False
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "GET" and path == "/v1/pedidos":
            return httpx.Response(200, json={"data": {"pedidos": self.items}})
        if request.method == "PATCH" and path.startswith("/v1/pedidos/"):
            if self.fail_patch:
                return httpx.Response(503, json={"error": "mantenimiento"})
            pid = path.rsplit("/", 1)[1]
            body = json.loads(request.content)
            self.patches.append((pid, body))
            for it in self.items:
                if it["id"] == pid:
                    it["estado"] = body["estado"]
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)


CONFIG = {
    "interval_minutes": 5, "list_path": "pedidos", "items_path": "data.pedidos",
    "fields": {"id": "id", "status": "estado", "title": "titulo", "quantity": "cant", "color": "color",
               "requester": "cliente.nombre"},
    "filter_field": "tipo", "filter_values": ["impresion_3d"],
    "status_in": {"nuevo": "received", "en_proceso": "printing", "cancelado": "cancelled", "cerrado": "delivered"},
    "status_out": {"received": "nuevo", "approved": "aprobado", "queued": "en_cola", "printing": "en_proceso",
                   "ready": "listo", "delivered": "cerrado", "rejected": "rechazado", "cancelled": "cancelado"},
    "push_method": "PATCH", "push_path": "pedidos/{id}",
    "push_body": {"estado": "{{status}}", "avance": "{{overall_pct}}", "ref": "HERA {{hera_code}}"},
}


@pytest.fixture
def tool(app):
    t = Herramienta()
    app.state.outbound_transport = httpx.MockTransport(t)
    rs.transport.value = app.state.outbound_transport
    yield t
    rs.transport.value = None


@pytest.fixture
def conn(client, login):
    h = login(Role.admin)
    c = client.post("/api/integrations/connections", headers=h, json={
        "name": "Mesa de pedidos", "kind": "http_api", "base_url": "https://93.184.215.14/v1",
        "auth_type": "bearer", "secret": "clave-herramienta"}).json()
    return c, h


def configurar(client, conn, **over):
    c, h = conn
    r = client.put(f"/api/integrations/connections/{c['id']}/request-sync", headers=h, json={**CONFIG, **over})
    assert r.status_code == 200, r.text
    return r.json()


def test_importa_solo_3d_abiertas_y_devuelve_el_estado(client, conn, tool):
    c, h = conn
    configurar(client, conn)
    r = client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"]["imported"] == 1          # A-2 es láser (filtro) y A-3 ya está cerrada
    assert body["counts"]["pushed"] == 1
    queue = client.get("/api/requests/queue", headers=h).json()
    assert [q["title"] for q in queue] == ["Engranaje"]
    req = queue[0]
    assert req["quantity"] == 3 and req["color"] == "Rojo" and req["status"] == "received"
    # Se autentica con el secreto de la conexión y envía la plantilla rellenada.
    assert tool.requests[0].headers["authorization"] == "Bearer clave-herramienta"
    assert tool.patches == [("A-1", {"estado": "nuevo", "avance": 5, "ref": f"HERA {req['code']}"})]
    # Gestión ve el origen y quién lo pidió en la herramienta.
    det = client.get(f"/api/requests/{req['id']}", headers=h).json()
    assert det["external"]["external_id"] == "A-1" and det["external"]["external_requester"] == "Luis Gómez"


def test_cambio_en_hera_llega_a_la_herramienta(client, conn, tool):
    c, h = conn
    configurar(client, conn)
    client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h)
    rid = client.get("/api/requests/queue", headers=h).json()[0]["id"]
    for st in ("approved", "queued", "printing"):
        r = client.post(f"/api/requests/{rid}/status", headers=h, json={"status": st})
        assert r.status_code == 200, r.text
    # Se envía al momento (tarea en segundo plano tras la respuesta).
    assert [p[1]["estado"] for p in tool.patches] == ["nuevo", "aprobado", "en_cola", "en_proceso"]
    assert tool.items[0]["estado"] == "en_proceso"
    # El avance también viaja.
    client.post(f"/api/requests/{rid}/progress", headers=h, json={"progress_pct": 50})
    assert tool.patches[-1][1]["avance"] == 35 + round(50 * 0.55)
    # Una lectura posterior no lo ve como cambio externo.
    r = client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h).json()
    assert r["counts"]["conflicts"] == 0 and r["counts"]["imported"] == 0


def test_herramienta_caida_deja_pendiente_y_se_reintenta(client, conn, tool):
    c, h = conn
    configurar(client, conn)
    client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h)
    rid = client.get("/api/requests/queue", headers=h).json()[0]["id"]
    tool.fail_patch = True
    r = client.post(f"/api/requests/{rid}/status", headers=h, json={"status": "approved"})
    assert r.status_code == 200                      # el fallo externo no revierte HERA
    cfg = client.get(f"/api/integrations/connections/{c['id']}/request-sync", headers=h).json()
    assert cfg["pending"] == 1
    links = client.get(f"/api/integrations/connections/{c['id']}/request-sync/links", headers=h).json()
    assert links[0]["push_pending"] and "503" in links[0]["last_error"]
    tool.fail_patch = False
    r = client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h).json()
    assert r["counts"]["pushed"] == 1 and tool.items[0]["estado"] == "aprobado"
    assert client.get(f"/api/integrations/connections/{c['id']}/request-sync", headers=h).json()["pending"] == 0


def test_cancelacion_externa_se_aplica_y_otros_cambios_no(client, conn, tool):
    c, h = conn
    configurar(client, conn)
    run = f"/api/integrations/connections/{c['id']}/request-sync/run"
    client.post(run, headers=h)
    rid = client.get("/api/requests/queue", headers=h).json()[0]["id"]
    # La herramienta intenta adelantar la fase: manda HERA y reenvía su estado.
    tool.items[0]["estado"] = "en_proceso"
    r = client.post(run, headers=h).json()
    assert r["counts"]["conflicts"] == 1 and r["counts"]["pushed"] == 1
    assert client.get(f"/api/requests/{rid}", headers=h).json()["status"] == "received"
    assert tool.items[0]["estado"] == "nuevo"
    # La herramienta cancela mientras espera: se aplica.
    tool.items[0]["estado"] = "cancelado"
    r = client.post(run, headers=h).json()
    assert r["counts"]["cancelled"] == 1
    det = client.get(f"/api/requests/{rid}", headers=h).json()
    assert det["status"] == "cancelled" and "Mesa de pedidos" in det["status_note"]


def test_datos_editados_fuera_se_actualizan_solo_antes_de_producir(client, conn, tool):
    c, h = conn
    configurar(client, conn)
    run = f"/api/integrations/connections/{c['id']}/request-sync/run"
    client.post(run, headers=h)
    rid = client.get("/api/requests/queue", headers=h).json()[0]["id"]
    tool.items[0]["color"] = "Azul"
    client.post(run, headers=h)
    assert client.get(f"/api/requests/{rid}", headers=h).json()["color"] == "Azul"
    client.post(f"/api/requests/{rid}/status", headers=h, json={"status": "approved"})
    tool.items[0]["color"] = "Verde"
    client.post(run, headers=h)
    assert client.get(f"/api/requests/{rid}", headers=h).json()["color"] == "Azul"


def test_vista_previa_no_guarda_y_avisa_estados_sin_traducir(client, conn, tool):
    c, h = conn
    tool.items.append({"id": "A-9", "estado": "pausado", "tipo": "impresion_3d", "titulo": "Pieza"})
    r = client.post(f"/api/integrations/connections/{c['id']}/request-sync/preview", headers=h, json=CONFIG)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 3 and body["unmapped_status"] == ["pausado"]
    assert body["items"][0]["hera_status"] == "received"
    assert client.get("/api/requests/queue", headers=h).json() == []
    assert tool.patches == []


def test_programador_respeta_intervalo_y_exige_token(client, conn, tool, monkeypatch):
    c, _ = conn
    configurar(client, conn, interval_minutes=10)
    assert client.post("/api/sync/run").status_code == 503          # sin token configurado
    monkeypatch.setattr(get_settings(), "sync_token", TOKEN)
    assert client.post("/api/sync/run", headers={"Authorization": "Bearer otro"}).status_code == 401
    ok = {"Authorization": f"Bearer {TOKEN}"}
    r = client.post("/api/sync/run", headers=ok).json()
    assert r["ran"] == 1 and r["results"]["Mesa de pedidos"]["imported"] == 1
    assert client.post("/api/sync/run", headers=ok).json()["ran"] == 0    # aún no toca
    with SessionLocal() as db:
        cfg = db.get(RequestSyncConfig, c["id"])
        cfg.last_run_at = datetime.now(UTC) - timedelta(minutes=11)
        db.commit()
    assert client.post("/api/sync/run", headers=ok).json()["ran"] == 1


def test_configuracion_valida_y_solo_gestion(client, conn, login, tool):
    c, h = conn
    url = f"/api/integrations/connections/{c['id']}/request-sync"
    bad = [
        {**CONFIG, "push_path": "pedidos"},                                  # falta {id}
        {**CONFIG, "list_path": "https://otro.servidor/pedidos"},           # fuera de la URL base
        {**CONFIG, "push_path": "../admin/{id}"},
        {**CONFIG, "fields": {"title": "titulo"}},                          # sin id ni estado
        {**CONFIG, "status_in": {"nuevo": "inventado"}},
        {**CONFIG, "fields": {**CONFIG["fields"], "id": "a b; drop"}},
        {**CONFIG, "interval_minutes": 0},
    ]
    for b in bad:
        assert client.put(url, headers=h, json=b).status_code == 422, b
    op = login(Role.operator)
    assert client.put(url, headers=op, json=CONFIG).status_code == 403
    assert client.post(url + "/run", headers=op).status_code == 403


def test_identificador_externo_no_escapa_de_la_ruta(client, conn, tool):
    c, h = conn
    tool.items[0]["id"] = "../../admin"
    configurar(client, conn)
    client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h)
    assert all(r.url.path.startswith("/v1/") for r in tool.requests)
    assert tool.requests[-1].url.raw_path.endswith(b"/v1/pedidos/..%2F..%2Fadmin")


def test_plantilla_conserva_tipos_y_no_evalua_codigo():
    out = rs.fill({"a": "{{progress}}", "b": "x {{progress}}%", "c": ["{{nada}}"], "d": "{{__import__}}"},
                  {"progress": 40})
    assert out == {"a": 40, "b": "x 40%", "c": ["{{nada}}"], "d": "{{__import__}}"}


def test_cambio_durante_un_envio_no_se_pierde(client, conn, tool):
    """Si HERA cambia mientras se envía el estado anterior, se envía también el nuevo."""
    from sqlalchemy import select

    from app.models import PrintRequest, RequestStatus

    c, h = conn
    configurar(client, conn)
    client.post(f"/api/integrations/connections/{c['id']}/request-sync/run", headers=h)
    rid = client.get("/api/requests/queue", headers=h).json()[0]["id"]
    original = tool.__call__

    def handler(request):
        resp = original(request)
        if request.method == "PATCH" and json.loads(request.content)["estado"] == "aprobado":
            with SessionLocal() as db:   # otra persona lo pasa a la cola en ese instante
                r = db.scalar(select(PrintRequest).where(PrintRequest.id == rid))
                r.status = RequestStatus.queued
                rs.mark_changed(db, r.id)
                db.commit()
        return resp

    client.app.state.outbound_transport = rs.transport.value = httpx.MockTransport(handler)
    client.post(f"/api/requests/{rid}/status", headers=h, json={"status": "approved"})
    assert [p[1]["estado"] for p in tool.patches][-2:] == ["aprobado", "en_cola"]
    links = client.get(f"/api/integrations/connections/{c['id']}/request-sync/links", headers=h).json()
    assert links[0]["push_pending"] is False and links[0]["external_status"] == "en_cola"
