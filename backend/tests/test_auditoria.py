"""Regresiones de la auditoría integral: cada prueba reproduce un hallazgo ya corregido."""

import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import event, select

from app import clock
from app.config import get_settings
from app.db import SessionLocal, get_engine
from app.models import AuditLog, Integration, IntegrationAuth, IntegrationKind, MaterialType, Role
from app.routers import auth as auth_r
from app.services import outbound

ADMIN = "admin@pruebas.sirynix.com"


def _bad_login(client, email, **headers):
    return client.post("/api/auth/login", json={"email": email, "password": "no-es-la-clave"}, headers=headers)


def _request(client, h, **extra):
    return client.post("/api/requests", headers=h, json={"title": "Pieza", "color": "Negro", "quantity": 1, **extra})


# ---------------------------------------------------------------- acceso

@pytest.fixture
def setting(monkeypatch):
    def _set(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(get_settings(), k, v)
    return _set


def test_cuenta_se_bloquea_aunque_cambie_la_ip(client, make_user, setting):
    """Antes el tope iba por IP + cuenta: rotando la IP se podía probar sin límite."""
    make_user(Role.admin)
    setting(trusted_proxy_hops=1)
    codes = [_bad_login(client, ADMIN, **{"x-forwarded-for": f"203.0.113.{i}"}).status_code for i in range(12)]
    assert codes == [401] * 10 + [429] * 2
    # El tope también vale entre procesos: sale de la auditoría, no solo de la memoria.
    auth_r.account_limiter._hits.clear()
    auth_r.limiter._hits.clear()
    assert _bad_login(client, "admin", **{"x-forwarded-for": "198.51.100.9"}).status_code == 429


def test_tope_por_ip_contra_muchas_cuentas(client, setting):
    setting(trusted_proxy_hops=1, login_ip_max_attempts=6)
    codes = [_bad_login(client, f"persona{i}@x.com", **{"x-forwarded-for": "203.0.113.7"}).status_code
             for i in range(8)]
    assert codes == [401] * 6 + [429] * 2


def test_cabecera_de_ip_falsa_no_cuenta(client, make_user, setting):
    make_user(Role.admin)
    # Sin proxy declarado la cabecera se ignora; con uno, solo vale el último valor.
    _bad_login(client, ADMIN, **{"x-forwarded-for": "9.9.9.9"})
    setting(trusted_proxy_hops=1)
    _bad_login(client, ADMIN, **{"x-forwarded-for": "9.9.9.9, 203.0.113.5"})
    with SessionLocal() as db:
        ips = [a.data["ip"] for a in db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert ips == ["testclient", "203.0.113.5"]


# ---------------------------------------------------------------- privacidad del panel

def test_actividad_del_panel_segun_permiso(client, login, pla):
    admin, viewer, operator = login(Role.admin), login(Role.viewer), login(Role.operator)
    client.post("/api/spools", headers=admin, json={
        "brand": "M", "material_type_id": pla, "color_name": "Negro", "initial_net_weight_g": 1000, "purchase_price": 1})
    rid = _request(client, admin).json()["id"]
    client.patch(f"/api/requests/{rid}/cost", headers=admin, json={"est_grams": 10})
    client.post("/api/users", headers=admin, json={"email": "n@x.com", "full_name": "Nueva Persona", "role": "viewer",
                                                    "password": "contraseña-larga-1"})
    seen = {k: {a["action"] for a in client.get("/api/dashboard", headers=h).json()["activity"]}
            for k, h in (("admin", admin), ("viewer", viewer), ("operator", operator))}
    assert seen["viewer"] == {"spool.create"}
    assert seen["operator"] == {"spool.create", "request.create"}
    assert {"user.create", "request.cost"} <= seen["admin"]
    assert "auth.login" not in seen["admin"]


def test_panel_muestra_la_cola_real(client, login):
    h = login(Role.admin)
    a, b = (_request(client, h).json()["id"] for _ in range(2))
    for s in ("approved", "queued", "printing"):
        client.post(f"/api/requests/{a}/status", headers=h, json={"status": s})
    q = client.get("/api/dashboard", headers=h).json()["requests"]
    assert (q["to_decide"], q["queued"], q["in_production"], q["late"]) == (1, 0, 1, 0)
    assert [r["id"] for r in q["running"]] == [a] and b


# ---------------------------------------------------------------- conexiones salientes

def _integ(url):
    return Integration(name="x", kind=IntegrationKind.http_api, base_url=url, auth_type=IntegrationAuth.none, events=[])


@pytest.mark.parametrize(("base", "path"), [
    ("https://a.com", "https://a.com.evil.com/x"),
    ("https://a.com", "https://a.com@evil.com/"),
    ("https://a.com", "http://a.com/x"),
    ("https://a.com:8443/api", "https://a.com/api/x"),
    ("https://a.com/api", "../api-privada/x"),
    ("https://a.com/api", "x/%2e%2e/%2e%2e/admin"),
])
def test_la_ruta_no_sale_de_la_conexion(base, path):
    with pytest.raises(outbound.BlockedDestination):
        outbound.http_call(_integ(base), "GET", path)


@pytest.mark.parametrize(("base", "path", "ok"), [
    ("https://a.com", "v1/items?x=1", True), ("https://a.com/api/", "/items", True), ("https://a.com/api", "", True)])
def test_rutas_normales_siguen_valiendo(base, path, ok):
    import httpx
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"url": str(r.url)}))
    assert outbound.http_call(_integ(base), "GET", path, transport=t).ok is ok


def test_cambiar_de_servidor_exige_repetir_el_secreto(client, login, monkeypatch):
    monkeypatch.setattr(outbound, "check_url", lambda url, **_: url)
    h = login(Role.admin)
    c = client.post("/api/integrations/connections", headers=h, json={
        "name": "Tickets", "kind": "http_api", "base_url": "https://a.com/api", "auth_type": "bearer",
        "secret": "s3creto"}).json()
    url = f"/api/integrations/connections/{c['id']}"
    r = client.patch(url, headers=h, json={"base_url": "https://otro.com/api"})
    assert r.status_code == 400 and "secreto" in r.json()["detail"]
    assert client.patch(url, headers=h, json={"base_url": "https://a.com/api/v2"}).status_code == 200
    assert client.patch(url, headers=h, json={"base_url": "https://otro.com", "secret": "nuevo"}).status_code == 200


# ---------------------------------------------------------------- validación

def test_nulos_y_valores_fuera_de_rango_dan_422(client, login, pla):
    h = login(Role.admin)
    me = client.get("/api/auth/me", headers=h).json()["user"]["id"]
    spool = client.post("/api/spools", headers=h, json={
        "brand": "M", "material_type_id": pla, "color_name": "Negro", "initial_net_weight_g": 1000,
        "purchase_price": 1}).json()["id"]
    printer = client.post("/api/printers", headers=h, json={
        "name": "P", "manufacturer": "F", "model": "M", "kind": "fdm", "connector": "manual"}).json()["id"]
    task = client.post("/api/maintenance/tasks", headers=h, json={
        "printer_id": printer, "name": "Limpiar", "interval_days": 7}).json()["id"]
    bad = [("PATCH", f"/api/users/{me}", {"full_name": None}), ("PATCH", f"/api/spools/{spool}", {"brand": None}),
           ("PATCH", f"/api/printers/{printer}", {"name": None}),
           ("PATCH", f"/api/maintenance/tasks/{task}", {"name": None}),
           ("POST", f"/api/spools/{spool}/movements", {"kind": "adjustment", "grams": 1e12, "reason": "x"}),
           ("PATCH", f"/api/spools/{spool}", {"notes": "a\x00b"})]
    for method, url, body in bad:
        assert client.request(method, url, headers=h, json=body).status_code == 422, (url, body)
    # Los opcionales sí se pueden vaciar.
    assert client.patch(f"/api/spools/{spool}", headers=h, json={"notes": None}).status_code == 200


@pytest.mark.parametrize("ip", ["127.0.0.1", "169.254.169.254", "0.0.0.0", "8.8.8.8"])  # noqa: S104
def test_impresora_solo_en_la_red_local(client, login, ip):
    r = client.post("/api/printers", headers=login(), json={
        "name": "P", "manufacturer": "F", "model": "M", "kind": "fdm", "connector": "flashforge_http",
        "ip_address": ip})
    assert r.status_code == 422


def test_solicitud_exige_titulo_color_y_fecha_validos(client, login):
    h = login(Role.requester)
    today = clock.local_date()
    assert _request(client, h, title="     ").status_code == 422
    assert _request(client, h, color="  ").status_code == 422
    assert _request(client, h, needed_by=str(today - timedelta(days=1))).status_code == 422
    r = _request(client, h, title="  Soporte   de pared ", needed_by=str(today))
    assert r.status_code == 201 and r.json()["title"] == "Soporte de pared"


def test_la_fecha_es_la_del_taller():
    # 1:30 UTC del día 2 son las 9:30 p. m. del día 1 en Santo Domingo.
    assert clock.local_date(datetime(2026, 5, 2, 1, 30, tzinfo=UTC)) == date(2026, 5, 1)


# ---------------------------------------------------------------- solicitudes

def test_operacion_reconoce_y_cancela_lo_suyo(client, login):
    op, req = login(Role.operator), login(Role.requester)
    mine, other = _request(client, op).json(), _request(client, req).json()
    assert mine["is_mine"] is True and mine["requester"] is None
    assert client.get(f"/api/requests/{other['id']}", headers=op).json()["is_mine"] is False
    assert client.post(f"/api/requests/{mine['id']}/cancel", headers=op).json()["status"] == "cancelled"


def test_dos_cambios_de_fase_a_la_vez_solo_vale_uno(client, login):
    h = login(Role.admin)
    rid = _request(client, h).json()["id"]
    codes: list[int] = []

    def go():
        codes.append(client.post(f"/api/requests/{rid}/status", headers=h, json={"status": "approved"}).status_code)

    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(codes) == [200] + [409] * 5
    assert [e["status"] for e in client.get(f"/api/requests/{rid}", headers=h).json()["events"]] == ["received", "approved"]


def test_las_listas_no_leen_los_adjuntos_ni_consultan_por_fila(client, login):
    h = login(Role.admin)
    for _ in range(6):
        rid = _request(client, h, material="PLA").json()["id"]
        r = client.post(f"/api/requests/{rid}/files?filename=a.stl", headers=h, content=b"solid x")
        assert r.status_code == 201
    sql: list[str] = []

    def spy(conn, cursor, statement, *_):
        sql.append(statement)

    for url in ("/api/requests", "/api/requests/queue"):
        sql.clear()
        event.listen(get_engine(), "before_cursor_execute", spy)
        try:
            rows = client.get(url, headers=h).json()
        finally:
            event.remove(get_engine(), "before_cursor_execute", spy)
        assert len(rows) == 6 and rows[0]["files"][0]["size"] == 7
        assert not any("print_request_files.data" in s for s in sql)
        assert len(sql) <= 14, (url, len(sql))
    f = rows[0]["files"][0]
    assert client.get(f"/api/requests/{rows[0]['id']}/files/{f['id']}", headers=h).content == b"solid x"


def test_posicion_en_mis_solicitudes(client, login):
    a, b = login(Role.requester), login(Role.admin)
    _request(client, b)
    _request(client, a)
    _request(client, a)
    assert [r["ahead"] for r in client.get("/api/requests", headers=a).json()] == [2, 1]


def test_costo_reconoce_el_codigo_del_material(client, login):
    h = login(Role.admin)
    with SessionLocal() as db:
        mt = MaterialType(code="PLA", name="Ácido poliláctico")
        db.add(mt)
        db.commit()
        mid = mt.id
    client.post("/api/spools", headers=h, json={"brand": "M", "material_type_id": mid, "color_name": "Negro",
                                                "initial_net_weight_g": 1000, "purchase_price": 1500})
    r = _request(client, h, material="PLA").json()
    assert float(r["cost"]["cost_per_gram"]) == 1.5
