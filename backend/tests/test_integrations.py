"""Integraciones: claves de API, servidor MCP de HERA, conexiones salientes y webhooks."""

import asyncio
import hashlib
import hmac
import ipaddress
import json
from datetime import UTC, datetime, timedelta

import httpx
import httpx2
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import ApiKey, AuditLog, IntegrationDelivery, Role, User
from app.services import events, outbound

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
PUBLIC_HOOK = "https://93.184.215.14/hera"  # IP pública literal: no depende de DNS en las pruebas


def _key(client, h, scopes, name="Agente de prueba", **kw):
    r = client.post("/api/integrations/keys", headers=h, json={"name": name, "scopes": scopes} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def _spool(client, h, pla, grams=1000):
    r = client.post("/api/spools", headers=h, json={
        "brand": "Marca", "material_type_id": str(pla), "color_name": "Negro", "color_hex": "#111111",
        "initial_net_weight_g": grams, "empty_spool_weight_g": 180, "purchase_price": 1500})
    assert r.status_code == 201, r.text
    return r.json()


def _rpc(client, token, method, params=None, id_=1):
    h = MCP_HEADERS | ({"Authorization": f"Bearer {token}"} if token else {})
    return client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": id_, "method": method,
                                                 "params": params or {}})


# ---------------------------------------------------------------- claves de API

def test_clave_se_muestra_una_vez_y_se_guarda_hasheada(client, login):
    h = login(Role.admin)
    k = _key(client, h, ["printers:view"])
    assert k["key"].startswith("hera_" + k["prefix"] + "_")
    listed = client.get("/api/integrations/keys", headers=h).json()
    assert "key" not in listed[0]
    with SessionLocal() as db:
        row = db.scalar(select(ApiKey))
        assert row.key_hash == hashlib.sha256(k["key"].encode()).hexdigest()
        assert k["key"] not in json.dumps({"h": row.key_hash, "p": row.prefix})


def test_solo_gestion_crea_claves_y_no_delega_lo_que_no_tiene(client, login):
    for role in (Role.operator, Role.requester, Role.viewer):
        h = login(role)
        assert client.post("/api/integrations/keys", headers=h,
                           json={"name": "x1", "scopes": ["printers:view"]}).status_code == 403
    admin = login(Role.admin)
    r = client.post("/api/integrations/keys", headers=admin, json={"name": "x2", "scopes": ["users:manage"]})
    assert r.status_code == 400  # gestión de usuarios no es delegable
    r = client.post("/api/integrations/keys", headers=admin, json={"name": "x3", "scopes": ["printers:control"]})
    assert r.status_code == 400  # control de impresoras tampoco


def test_api_rest_con_clave_respeta_alcances(client, login, pla):
    h = login(Role.admin)
    spool = _spool(client, h, pla)
    k = _key(client, h, ["printers:view", "inventory:view"])
    kh = {"Authorization": f"Bearer {k['key']}"}
    assert client.get("/api/printers", headers=kh).status_code == 200
    assert client.get("/api/spools", headers=kh).status_code == 200
    # Sin inventory:manage no puede mover inventario.
    r = client.post(f"/api/spools/{spool['id']}/movements", headers=kh, json={"kind": "consumption", "grams": 10})
    assert r.status_code == 403
    assert client.get("/api/dashboard", headers=kh).status_code == 403
    # Una clave no es una persona: no tiene /me ni puede emitir claves.
    assert client.get("/api/auth/me", headers=kh).status_code == 403
    assert client.post("/api/integrations/keys", headers=kh,
                       json={"name": "otra", "scopes": ["printers:view"]}).status_code == 403
    assert client.get("/api/users", headers=kh).status_code == 403


def test_clave_revocada_vencida_o_falsa_no_entra(client, login):
    h = login(Role.admin)
    k = _key(client, h, ["printers:view"])
    kh = {"Authorization": f"Bearer {k['key']}"}
    assert client.get("/api/printers", headers={"Authorization": "Bearer hera_0000_falsa"}).status_code == 401
    assert client.post(f"/api/integrations/keys/{k['id']}/revoke", headers=h).status_code == 200
    assert client.get("/api/printers", headers=kh).status_code == 401
    k2 = _key(client, h, ["printers:view"], name="vencida")
    with SessionLocal() as db:
        row = db.get(ApiKey, __import__("uuid").UUID(k2["id"]))
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    assert client.get("/api/printers", headers={"Authorization": f"Bearer {k2['key']}"}).status_code == 401


def test_permisos_de_clave_se_recortan_si_el_dueno_baja_de_rol(client, login, pla):
    h = login(Role.admin)
    spool = _spool(client, h, pla)
    k = _key(client, h, ["inventory:view", "inventory:manage"])
    kh = {"Authorization": f"Bearer {k['key']}"}
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.role == Role.admin))
        u.role = Role.viewer
        db.commit()
    r = client.post(f"/api/spools/{spool['id']}/movements", headers=kh, json={"kind": "consumption", "grams": 5})
    assert r.status_code == 403
    assert client.get("/api/spools", headers=kh).status_code == 200


def test_acciones_con_clave_quedan_auditadas(client, login, pla):
    h = login(Role.admin)
    spool = _spool(client, h, pla)
    k = _key(client, h, ["inventory:view", "inventory:manage"], name="Bot de taller")
    kh = {"Authorization": f"Bearer {k['key']}"}
    r = client.post(f"/api/spools/{spool['id']}/movements", headers=kh, json={"kind": "consumption", "grams": 12})
    assert r.status_code == 201
    with SessionLocal() as db:
        last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())).first()
        assert "vía Bot de taller" in last.summary
        assert last.data["api_key"] == k["prefix"]


# ---------------------------------------------------------------- servidor MCP de HERA

def test_mcp_exige_clave(client):
    r = _rpc(client, None, "tools/list")
    assert r.status_code == 401
    assert "resource_metadata" in r.headers["www-authenticate"]
    assert _rpc(client, "hera_0000_falsa", "tools/list").status_code == 401


def test_mcp_lista_y_ejecuta_herramientas(client, login, pla):
    h = login(Role.admin)
    _spool(client, h, pla, grams=750)
    k = _key(client, h, ["inventory:view", "printers:view", "dashboard:view"])
    init = _rpc(client, k["key"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                 "clientInfo": {"name": "prueba", "version": "1"}})
    assert init.status_code == 200, init.text
    assert init.json()["result"]["serverInfo"]["name"] == "HERA"
    tools = _rpc(client, k["key"], "tools/list").json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"resumen_panel", "listar_impresoras", "listar_bobinas", "consultar_bobina",
            "reservar_material", "liberar_reserva"} <= names
    assert not any("imprimir" in n or "pausar" in n or "cancelar" in n for n in names)
    res = _rpc(client, k["key"], "tools/call", {"name": "listar_bobinas", "arguments": {}}).json()["result"]
    assert not res.get("isError")
    data = res["structuredContent"]["result"]
    assert data[0]["code"] == "SPL-000001" and data[0]["remaining_g"] == "750.00"
    det = _rpc(client, k["key"], "tools/call", {"name": "consultar_bobina",
                                                "arguments": {"codigo": "spl-000001"}}).json()["result"]
    assert det["structuredContent"]["movimientos"][0]["kind"] == "receipt"
    panel = _rpc(client, k["key"], "tools/call", {"name": "resumen_panel", "arguments": {}}).json()["result"]
    assert panel["structuredContent"]["materials"]["remaining_g"] == "750.00"


def test_mcp_respeta_permisos_y_audita(client, login, pla):
    h = login(Role.admin)
    _spool(client, h, pla, grams=500)
    solo_lectura = _key(client, h, ["inventory:view"], name="Lector")
    res = _rpc(client, solo_lectura["key"], "tools/call", {
        "name": "reservar_material", "arguments": {"codigo_bobina": "SPL-000001", "gramos": 50}}).json()["result"]
    assert res["isError"] is True
    assert "inventory:manage" in res["content"][0]["text"]

    gestor = _key(client, h, ["inventory:view", "inventory:manage"], name="Agente MCP")
    res = _rpc(client, gestor["key"], "tools/call", {
        "name": "reservar_material", "arguments": {"codigo_bobina": "SPL-000001", "gramos": 50}}).json()["result"]
    assert not res.get("isError"), res
    assert res["structuredContent"]["grams"] == "50.00"
    spool = client.get("/api/spools", headers=h).json()[0]
    assert spool["reserved_g"] == "50.00" and spool["available_g"] == "450.00"
    with SessionLocal() as db:
        last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())).first()
        assert last.action == "inventory.reserve" and "vía Agente MCP" in last.summary

    # Sin material suficiente: error claro, sin reserva fantasma.
    res = _rpc(client, gestor["key"], "tools/call", {
        "name": "reservar_material", "arguments": {"codigo_bobina": "SPL-000001", "gramos": 9999}}).json()["result"]
    assert res["isError"] is True


def test_mcp_rechaza_host_no_permitido(client, login):
    h = login(Role.admin)
    k = _key(client, h, ["printers:view"])
    r = client.post("/mcp", headers=MCP_HEADERS | {"Authorization": f"Bearer {k['key']}", "Host": "atacante.example"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert r.status_code in (400, 403, 421)


def test_cliente_mcp_de_hera_contra_un_servidor_mcp(login, client, pla):
    """HERA como cliente MCP: se conecta a un servidor MCP (aquí, el propio HERA en memoria)."""
    h = login(Role.admin)
    _spool(client, h, pla)
    k = _key(client, h, ["inventory:view"])
    r = client.post("/api/integrations/connections", headers=h, json={
        "name": "MCP externo", "kind": "mcp_server", "base_url": "https://93.184.215.14/mcp",
        "auth_type": "bearer", "secret": k["key"]})
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["has_secret"] is True and "secret" not in conn

    from app.main import create_app
    from app.models import Integration
    app = create_app()  # servidor MCP "externo" independiente del cliente de pruebas

    async def run():
        async with app.router.lifespan_context(app):
            with SessionLocal() as db:
                integ = db.get(Integration, __import__("uuid").UUID(conn["id"]))

                def factory():
                    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://testserver",
                                              headers=outbound.auth_headers(integ))
                integ.base_url = "http://testserver/mcp"
                tools = await outbound.mcp_list_tools(integ, http_client=factory())
                called = await outbound.mcp_call_tool(integ, "listar_bobinas", {}, http_client=factory())
                return tools, called

    tools, called = asyncio.run(run())
    assert any(t["name"] == "listar_bobinas" for t in tools)
    assert called["is_error"] is False
    assert called["structured"]["result"][0]["code"] == "SPL-000001"


# ---------------------------------------------------------------- conexiones salientes

def _resolver(mapping):
    return lambda host: [ipaddress.ip_address(mapping.get(host, host))]


@pytest.mark.parametrize("url,msg", [
    ("ftp://x.example/", "http"),
    ("https://user:pw@api.example/", "usuario"),
    ("https://meta.example/", "no permitido"),      # 169.254.169.254
    ("https://local.example/", "no permitido"),     # 127.0.0.1
    ("https://lan.example/", "red privada"),        # 192.168.1.20
    ("http://api.example/", "HTTPS"),
])
def test_ssrf_bloquea_destinos_peligrosos(url, msg):
    res = _resolver({"x.example": "1.1.1.1", "api.example": "1.1.1.1", "meta.example": "169.254.169.254",
                     "local.example": "127.0.0.1", "lan.example": "192.168.1.20"})
    with pytest.raises(outbound.BlockedDestination, match=msg):
        outbound.check_url(url, allow_private=False, resolver=res)


def test_ssrf_permite_lan_solo_si_se_habilita():
    res = _resolver({"n8n.taller": "192.168.1.30", "api.example": "1.1.1.1"})
    assert outbound.check_url("http://n8n.taller:5678/webhook", allow_private=True, resolver=res)
    assert outbound.check_url("https://api.example/v1", allow_private=False, resolver=res)
    with pytest.raises(outbound.BlockedDestination):
        outbound.check_url("http://127.0.0.1:5678/", allow_private=True, resolver=res)


def test_conexion_api_llama_y_registra(app, client, login):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    app.state.outbound_transport = httpx.MockTransport(handler)
    h = login(Role.admin)
    conn = client.post("/api/integrations/connections", headers=h, json={
        "name": "ERP", "kind": "http_api", "base_url": "https://93.184.215.14/api/v1",
        "auth_type": "header", "auth_header_name": "X-Api-Key", "secret": "s3creto"}).json()
    r = client.post(f"/api/integrations/connections/{conn['id']}/test", headers=h)
    assert r.json()["ok"] is True
    r = client.post(f"/api/integrations/connections/{conn['id']}/call", headers=h,
                    json={"method": "POST", "path": "ordenes", "body": {"n": 1}})
    assert r.status_code == 200 and r.json()["result"] == {"ok": True, "path": "/api/v1/ordenes"}
    assert seen[-1].headers["x-api-key"] == "s3creto"
    # No se puede salir de la URL base.
    r = client.post(f"/api/integrations/connections/{conn['id']}/call", headers=h,
                    json={"method": "GET", "path": "../../admin"})
    assert r.status_code == 400
    deliveries = client.get(f"/api/integrations/connections/{conn['id']}/deliveries", headers=h).json()
    assert [d["action"] for d in deliveries] == ["POST /ordenes", "prueba"]
    # El secreto nunca vuelve en la API.
    listed = client.get("/api/integrations/connections", headers=h).text
    assert "s3creto" not in listed


def test_conexion_rechaza_destino_interno(client, login):
    h = login(Role.admin)
    r = client.post("/api/integrations/connections", headers=h, json={
        "name": "Metadatos", "kind": "http_api", "base_url": "http://169.254.169.254/latest/meta-data"})
    assert r.status_code == 400


def test_webhook_firmado_por_movimiento_y_stock_bajo(app, client, login, pla):
    received = []

    def handler(request: httpx.Request):
        received.append(request)
        return httpx.Response(204)

    events.dispatcher.sync = True
    events.dispatcher.transport = httpx.MockTransport(handler)
    try:
        h = login(Role.admin)
        hook = client.post("/api/integrations/connections", headers=h, json={
            "name": "Alertas", "kind": "webhook", "base_url": PUBLIC_HOOK, "secret": "firma-123",
            "events": ["inventario.movimiento", "inventario.stock_bajo"]})
        assert hook.status_code == 201, hook.text
        spool = _spool(client, h, pla, grams=150)
        r = client.post(f"/api/spools/{spool['id']}/movements", headers=h, json={"kind": "consumption", "grams": 60})
        assert r.status_code == 201
        evts = [req.headers["x-hera-event"] for req in received]
        assert evts == ["inventario.movimiento", "inventario.stock_bajo"]
        req = received[0]
        expected = "sha256=" + hmac.new(b"firma-123", req.headers["x-hera-timestamp"].encode() + b"." + req.content,
                                        hashlib.sha256).hexdigest()
        assert req.headers["x-hera-signature"] == expected
        body = json.loads(req.content)
        assert body["data"]["quantity_g"] == "-60.00" and body["data"]["spool_code"] == "SPL-000001"
        # Un segundo consumo ya bajo no repite la alerta de stock bajo.
        client.post(f"/api/spools/{spool['id']}/movements", headers=h, json={"kind": "consumption", "grams": 5})
        assert [r.headers["x-hera-event"] for r in received[2:]] == ["inventario.movimiento"]
        with SessionLocal() as db:
            assert db.query(IntegrationDelivery).count() == 3
    finally:
        events.dispatcher.sync = False
        events.dispatcher.transport = None


def test_webhook_caido_no_revierte_la_operacion(client, login, pla):
    events.dispatcher.sync = True
    events.dispatcher.transport = httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("caído")))
    try:
        h = login(Role.admin)
        client.post("/api/integrations/connections", headers=h, json={
            "name": "Caído", "kind": "webhook", "base_url": PUBLIC_HOOK, "events": ["inventario.movimiento"]})
        spool = _spool(client, h, pla)
        r = client.post(f"/api/spools/{spool['id']}/movements", headers=h, json={"kind": "consumption", "grams": 10})
        assert r.status_code == 201
        assert client.get(f"/api/spools/{spool['id']}", headers=h).json()["remaining_g"] == "990.00"
        with SessionLocal() as db:
            d = db.query(IntegrationDelivery).one()
            assert d.ok is False and "caído" in d.error
    finally:
        events.dispatcher.sync = False
        events.dispatcher.transport = None


def test_integraciones_solo_para_gestion(client, login):
    h = login(Role.operator)
    assert client.get("/api/integrations/catalog", headers=h).status_code == 403
    assert client.get("/api/integrations/connections", headers=h).status_code == 403
    admin = login(Role.admin)
    cat = client.get("/api/integrations/catalog", headers=admin).json()
    assert cat["mcp"]["endpoint"].endswith("/mcp")
    assert {t["name"] for t in cat["mcp"]["tools"]} >= {"listar_bobinas", "reservar_material"}
    assert "users:manage" not in {s["scope"] for s in cat["scopes"]}
