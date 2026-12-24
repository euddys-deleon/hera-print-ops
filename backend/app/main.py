import contextlib
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError

from .config import get_settings
from .db import SessionLocal
from .mcp_server import build_mcp
from .routers import (
    auth,
    dashboard,
    integrations,
    inventory,
    maintenance,
    printers,
    projects,
    reports,
    request_sync,
    requests,
)


def create_app() -> FastAPI:
    settings = get_settings()
    mcp = build_mcp()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(
        title="HERA — Operaciones de impresión 3D",
        version="0.2.0",
        docs_url="/api/docs" if settings.environment != "production" else None,
        openapi_url="/api/openapi.json" if settings.environment != "production" else None,
        lifespan=lifespan,
    )
    app.state.mcp = mcp
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                           allow_headers=["content-type", "x-csrf-token", "authorization"])

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(DataError)
    async def bad_value(request, exc):
        # Un valor que la base no admite (fuera de rango, texto con NUL) es un dato inválido, no un fallo.
        return JSONResponse({"detail": "Algún valor no es válido o está fuera de rango"}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/health/db")
    def health_db():
        # Comprueba solo que la base responde; no devuelve datos ni detalles del error.
        try:
            with SessionLocal() as db:
                db.execute(text("select 1"))
        except Exception as exc:  # noqa: BLE001
            # Una línea con el tipo y el mensaje del controlador (nunca incluye la contraseña).
            msg = " ".join(str(exc).split())[:400]
            logging.getLogger("hera").error("Base de datos no disponible: %s: %s", type(exc).__name__, msg)
            return JSONResponse({"status": "error", "db": "no disponible"}, status_code=503)
        return {"status": "ok", "db": "ok"}

    for r in (auth.router, auth.users_router, printers.router, inventory.router, dashboard.router,
              integrations.router, request_sync.router, requests.router, projects.router, maintenance.router,
              reports.router):
        app.include_router(r)

    # Servidor MCP (Streamable HTTP) en /mcp y metadatos OAuth de recurso protegido.
    app.mount("/", mcp._hera_http_app)
    return app


app = create_app()
