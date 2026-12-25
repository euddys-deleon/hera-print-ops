from __future__ import annotations

import hmac
import ipaddress
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import ApiKey, User, UserSession
from .security import API_KEY_PREFIX, API_KEY_SCOPES, ROLE_PERMISSIONS, token_digest

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class Actor:
    """Quién hace la petición: una persona con sesión o una herramienta con clave de API."""
    user: User
    session: UserSession | None
    ip: str | None
    api_key: ApiKey | None = None
    perms: set[str] = field(default_factory=set)

    def can(self, perm: str) -> bool:
        return perm in self.perms

    @property
    def via(self) -> str:
        return f"clave {self.api_key.name} ({self.api_key.prefix})" if self.api_key else "sesión"


def client_ip(request: Request) -> str | None:
    """Dirección del cliente. X-Forwarded-For solo se lee con proxies declarados y contando
    desde el final: lo que va antes lo pudo escribir el propio cliente."""
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if p.strip()]
        if len(chain) >= hops:
            try:
                return str(ipaddress.ip_address(chain[-hops]))
            except ValueError:
                pass
    return request.client.host if request.client else None


def actor_from_api_key(db: Session, token: str, ip: str | None) -> Actor | None:
    """Resuelve una clave `hera_…`. Permisos = alcances de la clave ∩ rol actual del dueño."""
    if not token.startswith(API_KEY_PREFIX):
        return None
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == token_digest(token)))
    now = datetime.now(UTC)
    if key is None or key.revoked_at is not None or (key.expires_at and key.expires_at <= now) \
            or not key.owner.is_active:
        return None
    perms = set(key.scopes or []) & set(API_KEY_SCOPES) & ROLE_PERMISSIONS.get(key.owner.role, set())
    # Registrar el último uso sin escribir en cada petición (precisión de 1 minuto).
    if key.last_used_at is None or (now - key.last_used_at).total_seconds() > 60:
        key.last_used_at = now
        db.commit()
    return Actor(user=key.owner, session=None, ip=ip, api_key=key, perms=perms)


def get_actor(request: Request, db: Session = Depends(get_db)) -> Actor:
    settings = get_settings()
    token: str | None = None
    via_cookie = False
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    else:
        token = request.cookies.get(settings.cookie_name)
        via_cookie = token is not None
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado")

    if not via_cookie and token.startswith(API_KEY_PREFIX):
        actor = actor_from_api_key(db, token, client_ip(request))
        if actor is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clave de API inválida, revocada o vencida")
        return actor

    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_digest(token)))
    now = datetime.now(UTC)
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now or not sess.user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión inválida o vencida")

    # Protección CSRF para sesiones por cookie (doble envío: cookie + cabecera).
    if via_cookie and request.method in UNSAFE_METHODS:
        header = request.headers.get("x-csrf-token", "")
        if not header or not hmac.compare_digest(header, sess.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Token CSRF inválido")

    return Actor(user=sess.user, session=sess, ip=client_ip(request),
                 perms=set(ROLE_PERMISSIONS.get(sess.user.role, set())))


def get_human_actor(actor: Actor = Depends(get_actor)) -> Actor:
    """Acciones reservadas a personas con sesión (no a claves de API)."""
    if actor.api_key is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Esta acción requiere una sesión de usuario")
    return actor


def require(perm: str, *, human_only: bool = False):
    def checker(actor: Actor = Depends(get_actor)) -> Actor:
        if human_only and actor.api_key is not None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Esta acción requiere una sesión de usuario")
        if not actor.can(perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permiso insuficiente")
        return actor

    return checker
