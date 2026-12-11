from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User, UserSession
from .security import has_perm, token_digest

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class Actor:
    user: User
    session: UserSession
    ip: str | None


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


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

    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_digest(token)))
    now = datetime.now(UTC)
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now or not sess.user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión inválida o vencida")

    # Protección CSRF para sesiones por cookie (doble envío: cookie + cabecera).
    if via_cookie and request.method in UNSAFE_METHODS:
        header = request.headers.get("x-csrf-token", "")
        if not header or not hmac.compare_digest(header, sess.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Token CSRF inválido")

    return Actor(user=sess.user, session=sess, ip=_client_ip(request))


def require(perm: str):
    def checker(actor: Actor = Depends(get_actor)) -> Actor:
        if not has_perm(actor.user.role, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permiso insuficiente")
        return actor

    return checker
