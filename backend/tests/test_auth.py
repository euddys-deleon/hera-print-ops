from app.models import Role

from .conftest import PASSWORD


def test_login_ok_y_me(client, make_user):
    u = make_user(Role.operator)
    r = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] is None  # por cookie no se devuelve el token
    assert "hera_session" in r.cookies
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "operator"
    assert "printers:control" in me.json()["permissions"]
    assert "users:manage" not in me.json()["permissions"]


def test_credenciales_incorrectas_y_limite(client, make_user):
    u = make_user(Role.admin)
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": u.email, "password": "mala"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 429


def test_usuario_inexistente_mismo_error(client):
    r = client.post("/api/auth/login", json={"email": "nadie@pruebas.sirynix.com", "password": "x"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Credenciales incorrectas"


def test_csrf_obligatorio_con_cookie(client, make_user, pla):
    u = make_user(Role.admin)
    r = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD})
    csrf = r.json()["csrf_token"]
    body = {"code": "PETG", "name": "PETG"}
    assert client.post("/api/material-types", json=body).status_code == 403
    assert client.post("/api/material-types", json=body, headers={"X-CSRF-Token": "otro"}).status_code == 403
    assert client.post("/api/material-types", json=body, headers={"X-CSRF-Token": csrf}).status_code == 201


def test_logout_invalida_sesion(client, login):
    h = login(Role.viewer)
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_sin_autenticacion(client):
    assert client.get("/api/printers").status_code == 401
    assert client.get("/api/dashboard").status_code == 401


def test_solicitante_no_controla_impresoras_ni_inventario(client, login, pla):
    h = login(Role.requester)
    assert client.get("/api/printers", headers=h).status_code == 403
    assert client.post("/api/printers", headers=h, json={}).status_code in (403, 422)
    r = client.post("/api/spools", headers=h, json={
        "brand": "X", "material_type_id": pla, "color_name": "Negro", "initial_net_weight_g": 1000,
        "purchase_price": 1000})
    assert r.status_code == 403
    assert client.get("/api/dashboard", headers=h).status_code == 200


def test_lectura_no_modifica(client, login, pla):
    h = login(Role.viewer)
    assert client.get("/api/spools", headers=h).status_code == 200
    r = client.post("/api/spools", headers=h, json={
        "brand": "X", "material_type_id": pla, "color_name": "Negro", "initial_net_weight_g": 1000,
        "purchase_price": 1000})
    assert r.status_code == 403


def test_solo_admin_crea_usuarios(client, login):
    body = {"email": "nuevo@pruebas.sirynix.com", "full_name": "Nuevo", "password": "x" * 12, "role": "operator"}
    hm = login(Role.production_manager)
    assert client.post("/api/users", headers=hm, json=body).status_code == 403
    ha = login(Role.admin)
    assert client.post("/api/users", headers=ha, json=body).status_code == 201
    assert client.post("/api/users", headers=ha, json=body).status_code == 409
    short = body | {"email": "otro@pruebas.sirynix.com", "password": "corta"}
    assert client.post("/api/users", headers=ha, json=short).status_code == 422
