from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, get_human_actor, require
from ..models import User, UserSession
from ..schemas import LoginIn, SessionOut, UserCreate, UserOut
from ..security import (
    ROLE_PERMISSIONS,
    LoginRateLimiter,
    Perm,
    burn_password_check,
    hash_password,
    new_token,
    token_digest,
    verify_password,
)
from ..services import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

_settings = get_settings()
limiter = LoginRateLimiter(_settings.login_max_attempts, _settings.login_window_seconds)


def _session_out(user: User, sess: UserSession, token: str | None = None) -> SessionOut:
    return SessionOut(
        user=UserOut.model_validate(user), csrf_token=sess.csrf_token, expires_at=sess.expires_at,
        permissions=sorted(ROLE_PERMISSIONS[user.role]), access_token=token,
    )


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, bearer: bool = False,
          db: Session = Depends(get_db)):
    settings = get_settings()
    ip = request.client.host if request.client else "?"
    key = f"{ip}|{body.email.lower()}"
    if limiter.blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos. Espere unos minutos.")
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        burn_password_check(body.password)
    if user is None or not user.is_active or not verify_password(user.password_hash, body.password):
        limiter.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credenciales incorrectas")
    limiter.reset(key)

    token = new_token()
    sess = UserSession(user_id=user.id, token_hash=token_digest(token), csrf_token=new_token(),
                       expires_at=datetime.now(UTC) + timedelta(hours=settings.session_hours))
    db.add(sess)
    db.flush()
    sess.user = user
    audit.record(db, actor=Actor(user=user, session=sess, ip=ip), action="auth.login",
                 entity_type="user", entity_id=user.id, summary=f"Inicio de sesión de {user.email}")
    db.commit()

    max_age = settings.session_hours * 3600
    response.set_cookie(settings.cookie_name, token, max_age=max_age, httponly=True,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    response.set_cookie(settings.csrf_cookie_name, sess.csrf_token, max_age=max_age, httponly=False,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    return _session_out(user, sess, token if bearer else None)


@router.post("/logout", status_code=204)
def logout(response: Response, actor: Actor = Depends(get_human_actor), db: Session = Depends(get_db)):
    sess = db.get(UserSession, actor.session.id)
    sess.revoked_at = datetime.now(UTC)
    audit.record(db, actor=actor, action="auth.logout", entity_type="user", entity_id=actor.user.id,
                 summary=f"Cierre de sesión de {actor.user.email}")
    db.commit()
    s = get_settings()
    response.delete_cookie(s.cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")


@router.get("/me", response_model=SessionOut)
def me(actor: Actor = Depends(get_human_actor)):
    return _session_out(actor.user, actor.session)


@users_router.get("", response_model=list[UserOut])
def list_users(actor: Actor = Depends(require(Perm.USERS_MANAGE)), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.full_name)).all()


@users_router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, actor: Actor = Depends(require(Perm.USERS_MANAGE)),
                db: Session = Depends(get_db)):
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password),
                role=body.role, department=body.department)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un usuario con ese correo") from None
    audit.record(db, actor=actor, action="user.create", entity_type="user", entity_id=user.id,
                 summary=f"Usuario {user.email} creado con rol {user.role.value}")
    db.commit()
    return user
