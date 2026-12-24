"""Módulo de integraciones: claves de API (entrada), servidor MCP de HERA (entrada) y
conexiones salientes hacia otras APIs, servidores MCP o webhooks.

Todo se reserva a personas con sesión y permiso integrations:manage (por defecto, solo
administración y jefatura de producción). Una clave de API nunca puede crear otra clave.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..models import ApiKey, Integration, IntegrationAuth, IntegrationDelivery, IntegrationKind
from ..schemas import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyOut,
    DeliveryOut,
    IntegrationCallIn,
    IntegrationIn,
    IntegrationOut,
    IntegrationUpdate,
)
from ..security import API_KEY_SCOPES, ROLE_PERMISSIONS, CredentialVault, Perm, new_api_key, token_digest
from ..services import audit, events, outbound

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
MANAGE = require(Perm.INTEGRATIONS_MANAGE, human_only=True)

KIND_LABEL = {IntegrationKind.http_api: "API REST", IntegrationKind.mcp_server: "servidor MCP",
              IntegrationKind.webhook: "webhook"}


def _out(i: Integration) -> IntegrationOut:
    o = IntegrationOut.model_validate(i)
    o.has_secret = i.secret_encrypted is not None
    return o


def _get(db: Session, integ_id: uuid.UUID) -> Integration:
    i = db.get(Integration, integ_id)
    if i is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conexión no encontrada")
    return i


def _validate(kind: IntegrationKind, url: str, auth_type: IntegrationAuth, header: str | None,
              evts: list[str]) -> str:
    try:
        url = outbound.check_url(url)
    except outbound.OutboundError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    if auth_type == IntegrationAuth.header and not header:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indique el nombre de la cabecera de autenticación")
    unknown = [e for e in evts if e not in events.EVENTS]
    if unknown:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Eventos desconocidos: {', '.join(unknown)}")
    if kind == IntegrationKind.webhook and not evts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Un webhook debe suscribir al menos un evento")
    if kind != IntegrationKind.webhook and evts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Solo los webhooks reciben eventos")
    return url


def _log(db: Session, i: Integration, action: str, res: outbound.CallResult) -> None:
    db.add(IntegrationDelivery(integration_id=i.id, action=action[:80], ok=res.ok, status_code=res.status_code,
                               duration_ms=res.duration_ms, error=res.error))


# ---------------------------------------------------------------- catálogo

@router.get("/catalog")
def catalog(request: Request, actor: Actor = Depends(MANAGE)):
    settings = get_settings()
    mcp = getattr(request.app.state, "mcp", None)
    from ..mcp_server import tool_catalog
    return {
        "scopes": [{"scope": k, "label": v, "allowed_for_you": k in ROLE_PERMISSIONS[actor.user.role]}
                   for k, v in API_KEY_SCOPES.items()],
        "events": [{"event": k, "label": v} for k, v in events.EVENTS.items()],
        "mcp": {"endpoint": settings.public_url.rstrip("/") + "/mcp", "transport": "streamable-http",
                "auth": "Authorization: Bearer <clave hera_…>",
                "tools": tool_catalog(mcp) if mcp else []},
        "rest": {"base": settings.public_url.rstrip("/") + "/api", "auth": "Authorization: Bearer <clave hera_…>"},
        "outbound_allow_private": settings.outbound_allow_private,
    }


# ---------------------------------------------------------------- claves de API

@router.get("/keys", response_model=list[ApiKeyOut])
def list_keys(actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    return db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all()


@router.post("/keys", response_model=ApiKeyCreated, status_code=201)
def create_key(body: ApiKeyCreate, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    scopes = sorted(set(body.scopes))
    bad = [s for s in scopes if s not in API_KEY_SCOPES]
    if bad:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Permisos no delegables: {', '.join(bad)}")
    beyond = [s for s in scopes if s not in ROLE_PERMISSIONS[actor.user.role]]
    if beyond:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"No puede delegar permisos que no tiene: {', '.join(beyond)}")
    prefix, key = new_api_key()
    k = ApiKey(name=body.name.strip(), prefix=prefix, key_hash=token_digest(key), scopes=scopes,
               created_by=actor.user.id,
               expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None)
    db.add(k)
    db.flush()
    audit.record(db, actor=actor, action="api_key.create", entity_type="api_key", entity_id=k.id,
                 summary=f"Clave de API «{k.name}» ({prefix}) creada", data={"scopes": scopes})
    db.commit()
    db.refresh(k)
    return ApiKeyCreated(**ApiKeyOut.model_validate(k).model_dump(), key=key)


@router.post("/keys/{key_id}/revoke", response_model=ApiKeyOut)
def revoke_key(key_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    k = db.get(ApiKey, key_id)
    if k is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clave no encontrada")
    if k.revoked_at is None:
        k.revoked_at = datetime.now(UTC)
        audit.record(db, actor=actor, action="api_key.revoke", entity_type="api_key", entity_id=k.id,
                     summary=f"Clave de API «{k.name}» ({k.prefix}) revocada")
        db.commit()
    return k


# ---------------------------------------------------------------- conexiones salientes

@router.get("/connections", response_model=list[IntegrationOut])
def list_connections(actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    return [_out(i) for i in db.scalars(select(Integration).order_by(Integration.name)).all()]


@router.post("/connections", response_model=IntegrationOut, status_code=201)
def create_connection(body: IntegrationIn, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    url = _validate(body.kind, body.base_url, body.auth_type, body.auth_header_name, body.events)
    i = Integration(name=body.name.strip(), kind=body.kind, base_url=url, auth_type=body.auth_type,
                    auth_header_name=body.auth_header_name, events=sorted(set(body.events)), enabled=body.enabled,
                    created_by=actor.user.id,
                    secret_encrypted=CredentialVault().encrypt({"secret": body.secret}) if body.secret else None)
    db.add(i)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una conexión con ese nombre") from None
    audit.record(db, actor=actor, action="integration.create", entity_type="integration", entity_id=i.id,
                 summary=f"Conexión {KIND_LABEL[i.kind]} «{i.name}» creada hacia {i.base_url}")
    db.commit()
    return _out(i)


@router.patch("/connections/{integ_id}", response_model=IntegrationOut)
def update_connection(integ_id: uuid.UUID, body: IntegrationUpdate, actor: Actor = Depends(MANAGE),
                      db: Session = Depends(get_db)):
    i = _get(db, integ_id)
    ch = body.model_dump(exclude_unset=True)
    url = _validate(i.kind, ch.get("base_url", i.base_url), ch.get("auth_type") or i.auth_type,
                    ch.get("auth_header_name", i.auth_header_name), ch.get("events", i.events) or [])
    if i.secret_encrypted is not None and "secret" not in ch and outbound.origin(url) != outbound.origin(i.base_url):
        # Con otro servidor, el secreto guardado saldría hacia quien indique la nueva URL.
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Al cambiar de servidor vuelva a escribir el secreto de la conexión (o bórrelo)")
    if "secret" in ch:
        secret = ch.pop("secret")
        i.secret_encrypted = CredentialVault().encrypt({"secret": secret}) if secret else None
    for k, v in ch.items():
        setattr(i, k, v)
    i.base_url = url
    if "base_url" in ch or "auth_type" in ch:
        i.last_test_ok, i.tools_cache = None, None
    audit.record(db, actor=actor, action="integration.update", entity_type="integration", entity_id=i.id,
                 summary=f"Conexión «{i.name}» actualizada", data={"fields": sorted(body.model_fields_set)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una conexión con ese nombre") from None
    return _out(i)


@router.delete("/connections/{integ_id}", status_code=204)
def delete_connection(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    i = _get(db, integ_id)
    db.execute(delete(IntegrationDelivery).where(IntegrationDelivery.integration_id == i.id))
    audit.record(db, actor=actor, action="integration.delete", entity_type="integration", entity_id=i.id,
                 summary=f"Conexión «{i.name}» eliminada")
    db.delete(i)
    db.commit()


def _run(coro):
    return asyncio.run(coro)


@router.post("/connections/{integ_id}/test")
def test_connection(integ_id: uuid.UUID, request: Request, actor: Actor = Depends(MANAGE),
                    db: Session = Depends(get_db)):
    """Prueba real: API → GET a la URL base; MCP → inicializa y lista herramientas;
    webhook → envía un evento firmado `hera.prueba`."""
    i = _get(db, integ_id)
    http_transport = getattr(request.app.state, "outbound_transport", None)
    mcp_client_factory = getattr(request.app.state, "mcp_http_client_factory", None)
    t0 = datetime.now(UTC)
    tools = None
    try:
        if i.kind == IntegrationKind.http_api:
            res = outbound.http_call(i, "GET", "", transport=http_transport)
            detail = f"Respondió HTTP {res.status_code} en {res.duration_ms} ms" if res.status_code else res.error
        elif i.kind == IntegrationKind.webhook:
            res = outbound.send_webhook(i, "hera.prueba", {"message": "Prueba de conexión desde HERA"},
                                        transport=http_transport)
            detail = f"El receptor respondió HTTP {res.status_code}" if res.status_code else res.error
        else:
            tools = _run(outbound.mcp_list_tools(
                i, http_client=mcp_client_factory(i) if mcp_client_factory else None))
            ms = int((datetime.now(UTC) - t0).total_seconds() * 1000)
            res = outbound.CallResult(True, 200, ms)
            detail = f"Servidor MCP conectado: {len(tools)} herramientas"
    except outbound.OutboundError as exc:
        res, detail = outbound.CallResult(False, None, 0, error=str(exc)), str(exc)
    except Exception as exc:  # noqa: BLE001 — errores de protocolo MCP / red
        msg = _flatten(exc)
        res, detail = outbound.CallResult(False, None, 0, error=msg), f"No se pudo conectar: {msg}"
    i.last_test_at, i.last_test_ok, i.last_test_detail = t0, res.ok, (detail or "")[:300]
    if tools is not None:
        i.tools_cache = tools
    _log(db, i, "prueba", res)
    audit.record(db, actor=actor, action="integration.test", entity_type="integration", entity_id=i.id,
                 summary=f"Prueba de «{i.name}»: {'correcta' if res.ok else 'fallida'}")
    db.commit()
    return {"ok": res.ok, "detail": detail, "tools": tools, "connection": _out(i).model_dump(mode="json")}


def _flatten(exc: BaseException) -> str:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return (str(exc) or type(exc).__name__)[:300]


@router.post("/connections/{integ_id}/call")
def call_connection(integ_id: uuid.UUID, body: IntegrationCallIn, request: Request,
                    actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    """Ejecuta una llamada real hacia la herramienta externa y devuelve su respuesta."""
    i = _get(db, integ_id)
    if not i.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "La conexión está desactivada")
    if i.kind == IntegrationKind.webhook:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Los webhooks solo envían eventos")
    t0 = datetime.now(UTC)
    if i.kind == IntegrationKind.http_api:
        try:
            res = outbound.http_call(i, body.method, body.path, json_body=body.body,
                                     transport=getattr(request.app.state, "outbound_transport", None))
        except outbound.OutboundError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
        action, result = f"{body.method} /{body.path.lstrip('/')}", res.body
    else:
        if not body.tool:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indique la herramienta MCP a ejecutar")
        factory = getattr(request.app.state, "mcp_http_client_factory", None)
        try:
            result = _run(outbound.mcp_call_tool(i, body.tool, body.arguments,
                                                 http_client=factory(i) if factory else None))
            ms = int((datetime.now(UTC) - t0).total_seconds() * 1000)
            res = outbound.CallResult(not result["is_error"], 200, ms,
                                      error="La herramienta devolvió un error" if result["is_error"] else None)
        except outbound.OutboundError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
        except Exception as exc:  # noqa: BLE001
            res, result = outbound.CallResult(False, None, 0, error=_flatten(exc)), None
        action = f"mcp:{body.tool}"
    _log(db, i, action, res)
    audit.record(db, actor=actor, action="integration.call", entity_type="integration", entity_id=i.id,
                 summary=f"Llamada {action} a «{i.name}»: {'correcta' if res.ok else 'fallida'}")
    db.commit()
    return {"ok": res.ok, "status_code": res.status_code, "duration_ms": res.duration_ms, "error": res.error,
            "result": result}


@router.get("/connections/{integ_id}/deliveries", response_model=list[DeliveryOut])
def list_deliveries(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    _get(db, integ_id)
    return db.scalars(select(IntegrationDelivery).where(IntegrationDelivery.integration_id == integ_id)
                      .order_by(IntegrationDelivery.id.desc()).limit(50)).all()
