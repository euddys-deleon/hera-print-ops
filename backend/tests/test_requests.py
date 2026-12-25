"""Solicitudes de impresión: registro, privacidad, cola, fases y adjuntos."""

from app.config import get_settings
from app.models import Role
from tests.conftest import PASSWORD

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

NUEVA = {"title": "Soporte de cámara", "description": "Para trípode", "width_mm": "40", "depth_mm": "30",
         "height_mm": "25.5", "color": "Negro", "quantity": 2, "priority": "high"}


def registrar(client, email="ana@cliente.com"):
    r = client.post("/api/auth/register?bearer=true", json={
        "full_name": "Ana Pérez", "email": email, "password": PASSWORD,
        "company": "Taller Norte", "job_title": "Diseñadora", "department": "Producto"})
    assert r.status_code == 201, r.text
    client.cookies.clear()
    return r.json(), {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_registro_crea_solicitante_sin_acceso_a_taller(client):
    s, h = registrar(client)
    assert s["user"]["role"] == "requester"
    assert s["user"]["company"] == "Taller Norte"
    assert s["permissions"] == ["requests:create"]
    for path in ("/api/printers", "/api/spools", "/api/dashboard", "/api/requests/queue", "/api/users"):
        assert client.get(path, headers=h).status_code == 403, path


def test_registro_valida_y_no_duplica(client):
    registrar(client)
    r = client.post("/api/auth/register", json={
        "full_name": "Otra", "email": "ANA@cliente.com", "password": PASSWORD,
        "company": "X S.A.", "job_title": "Jefe", "department": "Compras"})
    assert r.status_code == 409
    r = client.post("/api/auth/register", json={
        "full_name": "Sin empresa", "email": "b@cliente.com", "password": PASSWORD,
        "company": " ", "job_title": "Jefe", "department": "Compras"})
    assert r.status_code == 422
    r = client.post("/api/auth/register", json={
        "full_name": "Corta", "email": "c@cliente.com", "password": "corta",
        "company": "Empresa", "job_title": "Jefe", "department": "Compras"})
    assert r.status_code == 422


def test_registro_limitado_por_red(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    for i in range(5):
        registrar(client, f"u{i}@cliente.com")
    r = client.post("/api/auth/register", json={
        "full_name": "Sexta", "email": "u6@cliente.com", "password": PASSWORD,
        "company": "Empresa", "job_title": "Jefe", "department": "Compras"})
    assert r.status_code == 429


def test_solicitante_ve_avance_y_cola_sin_datos_privados(client, login):
    _, ana = registrar(client, "ana@cliente.com")
    _, beto = registrar(client, "beto@cliente.com")
    admin = login(Role.admin)

    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    assert a["code"].startswith("S-") and a["status"] == "received"
    assert a["overall_pct"] == 5 and a["ahead"] == 0
    assert a["requester"] is None and a["internal_priority"] is None and a["internal_notes"] is None

    b = client.post("/api/requests", headers=beto, json={**NUEVA, "title": "Llavero"}).json()
    assert b["ahead"] == 1  # la de Ana va antes

    # Administración ve empresa y puesto, y decide la prioridad en privado.
    q = client.get("/api/requests/queue", headers=admin).json()
    assert [x["title"] for x in q] == ["Soporte de cámara", "Llavero"]
    assert q[0]["requester"]["company"] == "Taller Norte" and q[0]["requester"]["job_title"] == "Diseñadora"
    r = client.patch(f"/api/requests/{b['id']}/internal", headers=admin,
                     json={"internal_priority": 10, "internal_notes": "Cliente clave"})
    assert r.status_code == 200
    assert client.get(f"/api/requests/{b['id']}", headers=beto).json()["ahead"] == 0
    mine = client.get(f"/api/requests/{a['id']}", headers=ana).json()
    assert mine["ahead"] == 1 and mine["internal_notes"] is None

    # Nadie ve solicitudes ajenas.
    assert client.get(f"/api/requests/{a['id']}", headers=beto).status_code == 404
    assert [x["title"] for x in client.get("/api/requests", headers=beto).json()] == ["Llavero"]
    assert client.patch(f"/api/requests/{a['id']}/internal", headers=ana, json={"internal_priority": 99}).status_code == 403
    assert client.post(f"/api/requests/{a['id']}/status", headers=ana, json={"status": "approved"}).status_code == 403


def test_fases_y_porcentaje(client, login):
    _, ana = registrar(client)
    admin = login(Role.admin)
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    url = f"/api/requests/{a['id']}"

    def paso(estado, **extra):
        r = client.post(f"{url}/status", headers=admin, json={"status": estado, **extra})
        assert r.status_code == 200, r.text
        return r.json()

    assert paso("approved")["overall_pct"] == 20
    assert paso("queued")["overall_pct"] == 30
    assert paso("printing")["overall_pct"] == 35
    r = client.post(f"{url}/progress", headers=admin, json={"progress_pct": 50})
    assert r.json()["overall_pct"] == 35 + 28
    assert paso("post_processing")["overall_pct"] == 92
    assert paso("ready", note="Pase por recepción")["status_note"] == "Pase por recepción"
    final = paso("delivered")
    assert final["overall_pct"] == 100 and final["ahead"] is None
    vista = client.get(url, headers=ana).json()
    assert [e["status"] for e in vista["events"]] == [
        "received", "approved", "queued", "printing", "post_processing", "ready", "delivered"]
    # Transición inválida.
    assert client.post(f"{url}/status", headers=admin, json={"status": "printing"}).status_code == 409


def test_operacion_avanza_produccion_pero_no_decide(client, login):
    _, ana = registrar(client)
    admin, op = login(Role.admin), login(Role.operator)
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    url = f"/api/requests/{a['id']}/status"
    assert client.post(url, headers=op, json={"status": "approved"}).status_code == 403
    q = client.get("/api/requests/queue", headers=op).json()
    assert q[0]["requester"] is None and q[0]["requester_name"] == "Ana Pérez"
    client.post(url, headers=admin, json={"status": "approved"})
    assert client.post(url, headers=op, json={"status": "queued"}).status_code == 200
    assert client.post(url, headers=op, json={"status": "printing"}).status_code == 200


def test_rechazo_exige_motivo_y_cancelar_solo_en_espera(client, login):
    _, ana = registrar(client)
    admin = login(Role.admin)
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    b = client.post("/api/requests", headers=ana, json=NUEVA).json()
    assert client.post(f"/api/requests/{a['id']}/status", headers=admin, json={"status": "rejected"}).status_code == 422
    r = client.post(f"/api/requests/{a['id']}/status", headers=admin, json={"status": "rejected", "note": "Excede el volumen"})
    assert r.json()["overall_pct"] is None
    assert client.post(f"/api/requests/{a['id']}/cancel", headers=ana).status_code == 409
    assert client.post(f"/api/requests/{b['id']}/cancel", headers=ana).json()["status"] == "cancelled"
    assert client.get("/api/requests/queue", headers=admin).json() == []


def test_adjuntos(client, login):
    _, ana = registrar(client)
    _, beto = registrar(client, "beto@cliente.com")
    admin = login(Role.admin)
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    url = f"/api/requests/{a['id']}/files"
    r = client.post(f"{url}?filename=foto.png", headers=ana, content=PNG)
    assert r.status_code == 201 and r.json()["kind"] == "image"
    f = r.json()
    r = client.post(f"{url}?filename=pieza.stl", headers=ana, content=b"solid x\nendsolid x\n")
    assert r.json()["kind"] == "model"
    # Imagen falsa, tipo no admitido, nombre con ruta.
    assert client.post(f"{url}?filename=x.png", headers=ana, content=b"<svg onload=alert(1)>").status_code == 415
    assert client.post(f"{url}?filename=x.html", headers=ana, content=b"<script>").status_code == 415
    r = client.post(f"{url}?filename=../../etc/c.stl", headers=ana, content=b"solid")
    assert r.json()["filename"] == "c.stl"
    # Descarga: imagen en línea con política restrictiva; modelo como archivo.
    d = client.get(f"{url}/{f['id']}", headers=ana)
    assert d.status_code == 200 and d.content == PNG and d.headers["content-disposition"].startswith("inline")
    assert "sandbox" in d.headers["content-security-policy"]
    assert client.get(f"{url}/{f['id']}", headers=beto).status_code == 404
    assert client.get(f"{url}/{f['id']}", headers=admin).status_code == 200
    # Tras la revisión el solicitante ya no cambia adjuntos.
    client.post(f"/api/requests/{a['id']}/status", headers=admin, json={"status": "approved"})
    assert client.post(f"{url}?filename=otra.png", headers=ana, content=PNG).status_code == 409
    assert client.delete(f"{url}/{f['id']}", headers=ana).status_code == 409


def test_adjunto_demasiado_grande(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "request_file_max_bytes", 100)
    _, ana = registrar(client)
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    r = client.post(f"/api/requests/{a['id']}/files?filename=g.stl", headers=ana, content=b"x" * 101)
    assert r.status_code == 413


def test_registro_cerrado(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "allow_self_registration", False)
    r = client.post("/api/auth/register", json={
        "full_name": "Ana", "email": "a@c.com", "password": PASSWORD,
        "company": "Empresa", "job_title": "Jefe", "department": "Compras"})
    assert r.status_code == 403
