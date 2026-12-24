from app.config import get_settings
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
    assert client.get("/api/dashboard", headers=h).status_code == 403
    assert client.get("/api/requests", headers=h).status_code == 200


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


# ---------------------------------------------------------------- gestor de usuarios

def _create(client, h, email, role="operator"):
    r = client.post("/api/users", headers=h, json={"email": email, "full_name": "Persona de prueba",
                                                   "password": PASSWORD, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def test_gestor_cambia_rol_y_cierra_sesiones(client, login):
    admin = login(Role.admin)
    u = _create(client, admin, "op1@pruebas.sirynix.com")
    tok = client.post("/api/auth/login?bearer=true", json={"email": u["email"], "password": PASSWORD}).json()["access_token"]
    client.cookies.clear()
    uh = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/auth/me", headers=uh).status_code == 200
    r = client.patch(f"/api/users/{u['id']}", headers=admin, json={"role": "viewer"})
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    assert client.get("/api/auth/me", headers=uh).status_code == 401  # sesión cerrada al cambiar rol
    listed = {x["email"]: x for x in client.get("/api/users", headers=admin).json()}
    assert listed[u["email"]]["last_login_at"] is not None


def test_desactivar_y_restablecer_contrasena(client, login):
    admin = login(Role.admin)
    u = _create(client, admin, "op2@pruebas.sirynix.com")
    assert client.patch(f"/api/users/{u['id']}", headers=admin, json={"is_active": False}).status_code == 200
    assert client.post("/api/auth/login", json={"email": u["email"], "password": PASSWORD}).status_code == 401
    client.patch(f"/api/users/{u['id']}", headers=admin, json={"is_active": True})
    nueva = "otra-clave-segura-456"
    assert client.post(f"/api/users/{u['id']}/reset-password", headers=admin,
                       json={"new_password": nueva}).status_code == 204
    assert client.post("/api/auth/login", json={"email": u["email"], "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": u["email"], "password": nueva}).status_code == 200
    assert client.post(f"/api/users/{u['id']}/reset-password", headers=admin,
                       json={"new_password": "corta"}).status_code == 422


def test_no_se_queda_sin_administradores(client, login):
    admin = login(Role.admin)
    me = client.get("/api/auth/me", headers=admin).json()["user"]
    assert client.patch(f"/api/users/{me['id']}", headers=admin, json={"role": "viewer"}).status_code == 409
    assert client.patch(f"/api/users/{me['id']}", headers=admin, json={"is_active": False}).status_code == 409
    otro = _create(client, admin, "admin2@pruebas.sirynix.com", role="admin")
    assert client.patch(f"/api/users/{otro['id']}", headers=admin, json={"role": "operator"}).status_code == 200


def test_solo_administracion_gestiona_usuarios(client, login):
    pm = login(Role.production_manager)
    assert client.get("/api/users", headers=pm).status_code == 403
    assert client.patch("/api/users/00000000-0000-0000-0000-000000000000", headers=pm,
                        json={"role": "admin"}).status_code == 403


def test_cambio_de_contrasena_propia(client, login):
    h = login(Role.operator)
    r = client.post("/api/auth/password", headers=h, json={"current_password": "mal", "new_password": "x" * 12})
    assert r.status_code == 400
    r = client.post("/api/auth/password", headers=h, json={"current_password": PASSWORD, "new_password": "nueva-clave-789"})
    assert r.status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 200  # conserva la sesión actual


def test_limite_de_intentos_persistente(client, make_user):
    from app.routers.auth import limiter
    u = make_user(Role.viewer)
    for _ in range(5):
        client.post("/api/auth/login", json={"email": u.email, "password": "incorrecta"})
    limiter._hits.clear()  # simula otra instancia sin memoria compartida
    r = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 429


def test_entrar_con_nombre_de_usuario(client, make_user):
    u = make_user(Role.admin, email="ana.perez@pruebas.sirynix.com")
    r = client.post("/api/auth/login", json={"email": "Ana.Perez", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["user"]["email"] == u.email
    # Si la parte local se repite en dos dominios, el usuario corto no basta: hay que usar el correo.
    make_user(Role.operator, email="ana.perez@otro.example.com")
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": "ana.perez", "password": PASSWORD})
    assert r.status_code == 401


def test_salud_de_la_base(client):
    r = client.get("/api/health/db")
    assert r.status_code == 200 and r.json()["db"] == "ok"


def test_recuperacion_llega_a_administracion(client, login, make_user):
    h = login(Role.admin)
    u = make_user(Role.operator, email="olvido@pruebas.sirynix.com")
    # Misma respuesta exista o no la cuenta.
    r1 = client.post("/api/auth/recovery", json={"email": "olvido"})
    r2 = client.post("/api/auth/recovery", json={"email": "nadie@pruebas.sirynix.com"})
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json()
    pend = client.get("/api/users/recovery-requests", headers=h).json()
    assert [p["email"] for p in pend] == [u.email]
    # Al restablecerla, la solicitud deja de estar pendiente.
    r = client.post(f"/api/users/{u.id}/reset-password", headers=h, json={"new_password": "temporal-segura-123"})
    assert r.status_code == 204
    assert client.get("/api/users/recovery-requests", headers=h).json() == []


def test_recuperacion_limitada_y_solo_administracion(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    for _ in range(3):
        assert client.post("/api/auth/recovery", json={"email": "x@pruebas.sirynix.com"}).status_code == 202
    assert client.post("/api/auth/recovery", json={"email": "x@pruebas.sirynix.com"}).status_code == 429
    h = login(Role.operator)
    assert client.get("/api/users/recovery-requests", headers=h).status_code == 403
