"""Servidor MCP de HERA (Streamable HTTP en /mcp).

Permite que asistentes y herramientas compatibles con MCP (Claude, IDEs, agentes)
consulten HERA y hagan operaciones de inventario permitidas. Autenticación: la misma
clave de API `hera_…` (cabecera Authorization: Bearer). Cada herramienta comprueba el
permiso concreto y todo cambio queda en la auditoría marcado con la clave.

No hay herramientas de control de impresoras: iniciar, pausar o cancelar trabajos
llega en la Fase 3 y solo para capacidades verificadas en la máquina.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal
from .deps import Actor, actor_from_api_key
from .models import Spool
from .routers import dashboard as dash_r
from .routers import inventory as inv_r
from .routers import printers as prn_r
from .schemas import MovementOut, ReservationIn, ReservationOut
from .security import Perm

INSTRUCTIONS = (
    "HERA gestiona el departamento de impresión 3D de SIRYNIX: impresoras, bobinas de filamento "
    "(en gramos, con libro de movimientos), reservas y panel. Los pesos 'restante' salen del libro de "
    "movimientos; 'disponible' = restante - reservado. Un estado de impresora 'unverified' significa que "
    "nunca se probó la conexión: no lo presente como disponible. No hay control remoto de impresoras."
)


class HeraTokenVerifier:
    """Valida claves `hera_…` contra la base de datos (solo se guarda su SHA-256)."""

    async def verify_token(self, token: str) -> AccessToken | None:
        with SessionLocal() as db:
            actor = actor_from_api_key(db, token, None)
            if actor is None:
                return None
            return AccessToken(token=token, client_id=actor.api_key.prefix, scopes=sorted(actor.perms),
                               subject=str(actor.user.id))


class ToolDenied(ToolError):
    """Error visible para el cliente MCP (mensaje en español, sin datos internos)."""


def _actor(db, perm: str) -> Actor:
    tok = get_access_token()
    actor = actor_from_api_key(db, tok.token, None) if tok else None
    if actor is None:
        raise ToolDenied("Clave inválida, revocada o vencida")
    if not actor.can(perm):
        raise ToolDenied(f"La clave no tiene el permiso '{perm}'")
    return actor


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, list):
        return [_plain(o) for o in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    return obj


def _call(fn):
    try:
        return fn()
    except HTTPException as exc:
        raise ToolDenied(exc.detail if isinstance(exc.detail, str) else str(exc.detail)) from None


def _spool_by_code(db, code: str) -> Spool:
    s = db.scalar(select(Spool).where(Spool.code == code.strip().upper()))
    if s is None:
        raise ToolDenied(f"No existe la bobina {code}")
    return s


READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def build_mcp() -> MCPServer:
    settings = get_settings()
    public = settings.public_url.rstrip("/")
    host = urlsplit(public).netloc
    mcp = MCPServer(
        name="HERA",
        title="HERA — Operaciones de impresión 3D (SIRYNIX)",
        instructions=INSTRUCTIONS,
        version="0.2.0",
        website_url="https://sirynix.com",
        token_verifier=HeraTokenVerifier(),
        # Las claves hera_… solo sirven para este HERA: el verificador ya valida su destino.
        auth=AuthSettings(issuer_url=public, resource_server_url=f"{public}/mcp", validate_token_resource=False),
    )

    @mcp.tool(title="Resumen del panel", annotations=READ)
    def resumen_panel() -> dict[str, Any]:
        """Panel de operaciones: impresoras por estado, inventario total, reservado, disponible,
        bobinas bajas y valor del inventario en RD$. Los módulos aún no construidos vienen como no disponibles."""
        with SessionLocal() as db:
            a = _actor(db, Perm.DASHBOARD_VIEW)
            return _call(lambda: dash_r.dashboard(actor=a, db=db))

    @mcp.tool(title="Listar impresoras", annotations=READ)
    def listar_impresoras(incluir_inactivas: bool = False) -> list[dict[str, Any]]:
        """Impresoras registradas con estado de conexión, última lectura real y capacidades
        (declaradas / verificadas). Nunca inventa estados."""
        with SessionLocal() as db:
            a = _actor(db, Perm.PRINTERS_VIEW)
            return _plain(_call(lambda: prn_r.list_printers(include_inactive=incluir_inactivas, actor=a, db=db)))

    @mcp.tool(title="Listar bobinas", annotations=READ)
    def listar_bobinas(material: str | None = None, color: str | None = None,
                       solo_bajas: bool = False) -> list[dict[str, Any]]:
        """Bobinas de filamento con gramos restantes, reservados y disponibles, costo por gramo
        y alerta de stock bajo. Filtros opcionales por código de material (PLA, PETG…) y color."""
        with SessionLocal() as db:
            a = _actor(db, Perm.INVENTORY_VIEW)
            return _plain(_call(lambda: inv_r.list_spools(material=material, color=color, include_archived=False,
                                                           low_only=solo_bajas, actor=a, db=db)))

    @mcp.tool(title="Consultar bobina", annotations=READ)
    def consultar_bobina(codigo: str) -> dict[str, Any]:
        """Detalle de una bobina por su código (p. ej. SPL-000001) con sus últimos 20 movimientos."""
        with SessionLocal() as db:
            a = _actor(db, Perm.INVENTORY_VIEW)
            s = _spool_by_code(db, codigo)
            out = _plain(_call(lambda: inv_r.get_spool(s.id, actor=a, db=db)))
            movs = _call(lambda: inv_r.list_movements(s.id, actor=a, db=db))[:20]
            out["movimientos"] = [MovementOut.model_validate(m).model_dump(mode="json") for m in movs]
            return out

    @mcp.tool(title="Reservar material", annotations=WRITE)
    def reservar_material(codigo_bobina: str, gramos: float, nota: str | None = None,
                          referencia: str | None = None) -> dict[str, Any]:
        """Reserva gramos de una bobina para un trabajo. Falla si no hay disponible suficiente
        (devuelve cuánto falta). Requiere el permiso inventory:manage."""
        with SessionLocal() as db:
            a = _actor(db, Perm.INVENTORY_MANAGE)
            s = _spool_by_code(db, codigo_bobina)
            body = ReservationIn(spool_id=s.id, grams=Decimal(str(gramos)), note=nota,
                                 reference_type="mcp" if referencia else None, reference_id=referencia)
            r = _call(lambda: inv_r.create_reservation(body, actor=a, db=db))
            return ReservationOut.model_validate(r).model_dump(mode="json")

    @mcp.tool(title="Liberar reserva", annotations=WRITE)
    def liberar_reserva(reserva_id: str) -> dict[str, Any]:
        """Libera una reserva activa y devuelve el material a disponible. Requiere inventory:manage."""
        with SessionLocal() as db:
            a = _actor(db, Perm.INVENTORY_MANAGE)
            try:
                rid = uuid.UUID(reserva_id)
            except ValueError:
                raise ToolDenied("Identificador de reserva inválido") from None
            r = _call(lambda: inv_r.release_reservation(rid, actor=a, db=db))
            return ReservationOut.model_validate(r).model_dump(mode="json")

    mcp._hera_http_app = mcp.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=sorted({host, "localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "testserver",
                                  *settings.extra_allowed_hosts}),
            allowed_origins=[public],
        ),
        host=urlsplit(public).hostname or "127.0.0.1",
    )
    return mcp


def tool_catalog(mcp: MCPServer) -> list[dict[str, Any]]:
    return [{"name": t.name, "title": t.title, "description": (t.description or "").strip(),
             "read_only": bool(t.annotations and t.annotations.read_only_hint)}
            for t in mcp._tool_manager.list_tools()]
