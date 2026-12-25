import os

from cryptography.fernet import Fernet

os.environ.setdefault("HERA_DATABASE_URL", "postgresql+psycopg://hera@/hera_test?host=/tmp&port=5433")
os.environ["HERA_SECRET_KEY"] = Fernet.generate_key().decode()
os.environ["HERA_COOKIE_SECURE"] = "false"
os.environ["HERA_ENVIRONMENT"] = "test"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, get_engine, reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import MaterialType, Role, User  # noqa: E402
from app.routers.auth import account_limiter, limiter, recovery_limiter, register_limiter  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "contraseña-segura-123"
HERE = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture(scope="session", autouse=True)
def _schema():
    reset_engine(get_settings().database_url)
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "migrations"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean():
    with get_engine().begin() as conn:
        conn.execute(text(
            "TRUNCATE request_sync_links, request_sync_configs, maintenance_logs, maintenance_tasks, cost_settings, projects, print_request_events, print_request_files, print_requests, integration_deliveries, integrations, api_keys, audit_log, inventory_movements, material_reservations, printer_channels, "
            "printer_capabilities, printers, spools, material_types, user_sessions, users RESTART IDENTITY CASCADE"))
    limiter._hits.clear()
    account_limiter._hits.clear()
    recovery_limiter._hits.clear()
    register_limiter._hits.clear()
    yield


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_user():
    def _make(role: Role, email: str | None = None) -> User:
        with SessionLocal() as db:
            u = User(email=email or f"{role.value}@pruebas.sirynix.com", full_name=f"Usuario {role.value}",
                     password_hash=hash_password(PASSWORD), role=role)
            db.add(u)
            db.commit()
            return u
    return _make


@pytest.fixture
def login(client, make_user):
    def _login(role: Role = Role.admin) -> dict:
        u = make_user(role)
        r = client.post("/api/auth/login?bearer=true", json={"email": u.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        client.cookies.clear()
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login


@pytest.fixture
def pla(client):
    with SessionLocal() as db:
        mt = MaterialType(code="PLA", name="PLA", min_stock_g=500)
        db.add(mt)
        db.commit()
        return mt.id
