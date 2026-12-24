from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, client_ip, get_human_actor, require
from ..models import AuditLog, Role, User, UserSession
from ..schemas import (
    LoginIn,
    PasswordChange,
    PasswordReset,
    RecoveryIn,
    RecoveryRequestOut,
    RegisterIn,
    SessionOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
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
account_limiter = LoginRateLimiter(_settings.login_account_max_attempts, _settings.login_window_seconds)

ROLE_LABEL = {Role.admin: "Administración", Role.production_manager: "Responsable de producción",
              Role.operator: "Operación", Role.requester: "Solicitante", Role.viewer: "Solo lectura"}


def _recent_failures(db: Session, field: str, value: str, *, since_last_login: bool) -> int:
    """Fallos recientes guardados en la auditoría: funciona aunque haya varias instancias
    (p. ej. funciones sin servidor), a diferencia del límite en memoria."""
    since = datetime.now(UTC) - timedelta(seconds=get_settings().login_window_seconds)
    match = AuditLog.data[field].as_string() == value
    if since_last_login:
        last_ok = db.scalar(select(func.max(AuditLog.at)).where(
            AuditLog.action == "auth.login", AuditLog.at > since, match))
        since = last_ok or since
    return db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "auth.login_failed", AuditLog.at > since, match)) or 0


def _login_blocked(db: Session, key: str, account: str, ip: str) -> bool:
    """Tres topes: origen + cuenta, cuenta desde cualquier origen y, si la dirección es
    fiable, origen contra muchas cuentas."""
    s = get_settings()
    if limiter.blocked(key) or account_limiter.blocked(account):
        return True
    if _recent_failures(db, "key", key, since_last_login=True) >= s.login_max_attempts:
        return True
    if _recent_failures(db, "account", account, since_last_login=True) >= s.login_account_max_attempts:
        return True
    return s.trusted_proxy_hops > 0 and \
        _recent_failures(db, "ip", ip, since_last_login=False) >= s.login_ip_max_attempts


def _revoke_sessions(db: Session, user_id, keep=None) -> int:
    stmt = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if keep is not None:
        stmt = stmt.where(UserSession.id != keep)
    return db.execute(stmt.values(revoked_at=datetime.now(UTC))).rowcount or 0


def _session_out(user: User, sess: UserSession, token: str | None = None) -> SessionOut:
    return SessionOut(
        user=UserOut.model_validate(user), csrf_token=sess.csrf_token, expires_at=sess.expires_at,
        permissions=sorted(ROLE_PERMISSIONS[user.role]), access_token=token,
    )


def _find_login_user(db: Session, ident: str) -> User | None:
    """Correo completo, o usuario = parte local del correo cuando no hay ambigüedad."""
    if "@" in ident:
        return db.scalar(select(User).where(User.email == ident))
    matches = db.scalars(select(User).where(func.split_part(User.email, "@", 1) == ident).limit(2)).all()
    return matches[0] if len(matches) == 1 else None


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, bearer: bool = False,
          db: Session = Depends(get_db)):
    ip = client_ip(request) or "?"
    ident = body.email.strip().lower()
    key = f"{ip}|{ident}"
    user = _find_login_user(db, ident)
    # Correo y usuario corto son la misma cuenta: el tope cuenta la cuenta, no lo que se escribió.
    account = user.email if user else ident
    if _login_blocked(db, key, account, ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos. Espere unos minutos.")
    if user is None:
        burn_password_check(body.password)
    if user is None or not user.is_active or not verify_password(user.password_hash, body.password):
        limiter.fail(key)
        account_limiter.fail(account)
        audit.record(db, actor=None, action="auth.login_failed", entity_type="user",
                     entity_id=user.id if user else None,
                     summary="Intento de inicio de sesión fallido",
                     data={"key": key, "account": account, "ip": ip})
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credenciales incorrectas")
    limiter.reset(key)
    account_limiter.reset(account)
    return _start_session(db, user, ip, response, bearer, key)


def _start_session(db: Session, user: User, ip: str, response: Response, bearer: bool, key: str) -> SessionOut:
    settings = get_settings()
    token = new_token()
    sess = UserSession(user_id=user.id, token_hash=token_digest(token), csrf_token=new_token(),
                       expires_at=datetime.now(UTC) + timedelta(hours=settings.session_hours))
    db.add(sess)
    db.flush()
    sess.user = user
    audit.record(db, actor=Actor(user=user, session=sess, ip=ip), action="auth.login",
                 entity_type="user", entity_id=user.id, summary=f"Inicio de sesión de {user.email}",
                 data={"key": key, "account": user.email})
    db.commit()

    max_age = settings.session_hours * 3600
    response.set_cookie(settings.cookie_name, token, max_age=max_age, httponly=True,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    response.set_cookie(settings.csrf_cookie_name, sess.csrf_token, max_age=max_age, httponly=False,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    return _session_out(user, sess, token if bearer else None)


register_limiter = LoginRateLimiter(5, 3600)


def _per_origin(strict: int, shared: int) -> int:
    """Tope por origen. Sin proxy declarado todos los usuarios pueden llegar con la dirección
    de la web (Docker), así que un tope estrecho cerraría el paso a toda la empresa."""
    return strict if get_settings().trusted_proxy_hops > 0 else shared


@router.post("/register", response_model=SessionOut, status_code=201)
def register(body: RegisterIn, request: Request, response: Response, bearer: bool = False,
             db: Session = Depends(get_db)):
    """Alta abierta de solicitantes. Solo crea el rol «Solicitante»: pedir impresiones y
    seguir las propias; sin acceso a impresoras, inventario ni panel."""
    if not get_settings().allow_self_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "El registro está cerrado. Pida una cuenta a la administración")
    ip = client_ip(request) or "?"
    recent = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "auth.registered", AuditLog.data["ip"].as_string() == ip,
        AuditLog.at > datetime.now(UTC) - timedelta(hours=1)))
    limit = _per_origin(5, 30)
    if register_limiter.blocked(ip, limit) or (recent or 0) >= limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados registros desde esta red. Espere una hora.")
    register_limiter.fail(ip)
    email = str(body.email).strip().lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una cuenta con ese correo. Use «¿Olvidaste tu contraseña?»")
    user = User(email=email, full_name=body.full_name, password_hash=hash_password(body.password),
                role=Role.requester, company=body.company, job_title=body.job_title, department=body.department)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una cuenta con ese correo") from None
    audit.record(db, actor=None, action="auth.registered", entity_type="user", entity_id=user.id,
                 summary=f"Registro de solicitante {email} ({body.company})", data={"ip": ip})
    response.status_code = status.HTTP_201_CREATED
    return _start_session(db, user, ip, response, bearer, f"{ip}|{email}")


RECOVERY_MSG = ("Si la cuenta existe y está activa, la administración recibió la solicitud. "
                "Te entregarán una contraseña temporal por un canal seguro.")
recovery_limiter = LoginRateLimiter(3, 900)


@router.post("/recovery", status_code=202)
def request_recovery(body: RecoveryIn, request: Request, db: Session = Depends(get_db)):
    """Solicitud de recuperación sin correo saliente: queda en la auditoría y la ve la
    administración en Usuarios. La respuesta es siempre la misma (no revela si la cuenta existe)."""
    ip = client_ip(request) or "?"
    if recovery_limiter.blocked(ip, _per_origin(3, 20)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiadas solicitudes. Espere unos minutos.")
    recovery_limiter.fail(ip)
    user = _find_login_user(db, body.email.strip().lower())
    if user is not None and user.is_active:
        recent = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "auth.recovery_requested", AuditLog.entity_id == str(user.id),
            AuditLog.at > datetime.now(UTC) - timedelta(minutes=15)))
        if not recent:
            audit.record(db, actor=None, action="auth.recovery_requested", entity_type="user", entity_id=user.id,
                         summary=f"Solicitud de recuperación de contraseña de {user.email}", data={"ip": ip})
            db.commit()
    return {"detail": RECOVERY_MSG}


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


@router.post("/password", status_code=204)
def change_own_password(body: PasswordChange, actor: Actor = Depends(get_human_actor),
                        db: Session = Depends(get_db)):
    user = db.get(User, actor.user.id)
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta")
    user.password_hash = hash_password(body.new_password)
    closed = _revoke_sessions(db, user.id, keep=actor.session.id)
    audit.record(db, actor=actor, action="user.password_change", entity_type="user", entity_id=user.id,
                 summary=f"{user.email} cambió su contraseña ({closed} sesiones cerradas)")
    db.commit()


MANAGE_USERS = require(Perm.USERS_MANAGE, human_only=True)


def _get_user(db: Session, user_id) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    return u


def _active_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == Role.admin, User.is_active.is_(True)))


@users_router.get("", response_model=list[UserOut])
def list_users(actor: Actor = Depends(MANAGE_USERS), db: Session = Depends(get_db)):
    users = db.scalars(select(User).order_by(User.is_active.desc(), User.full_name)).all()
    last = dict(db.execute(select(UserSession.user_id, func.max(UserSession.created_at))
                           .group_by(UserSession.user_id)).all())
    now = datetime.now(UTC)
    active = dict(db.execute(select(UserSession.user_id, func.count()).where(
        UserSession.revoked_at.is_(None), UserSession.expires_at > now).group_by(UserSession.user_id)).all())
    out = []
    for u in users:
        o = UserOut.model_validate(u)
        o.last_login_at, o.active_sessions = last.get(u.id), active.get(u.id, 0)
        out.append(o)
    return out


@users_router.get("/recovery-requests", response_model=list[RecoveryRequestOut])
def recovery_requests(actor: Actor = Depends(MANAGE_USERS), db: Session = Depends(get_db)):
    """Solicitudes de los últimos 30 días que siguen pendientes: sin restablecimiento
    ni cambio de contraseña posterior."""
    since = datetime.now(UTC) - timedelta(days=30)
    rows = db.execute(select(AuditLog.entity_id, func.max(AuditLog.at)).where(
        AuditLog.action == "auth.recovery_requested", AuditLog.at > since).group_by(AuditLog.entity_id)).all()
    out: list[RecoveryRequestOut] = []
    for uid, at in rows:
        done = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action.in_(("user.password_reset", "user.password_change")),
            AuditLog.entity_id == uid, AuditLog.at > at))
        user = db.get(User, uuid.UUID(uid))
        if not done and user is not None and user.is_active:
            out.append(RecoveryRequestOut(user_id=user.id, email=user.email, full_name=user.full_name,
                                          requested_at=at))
    return sorted(out, key=lambda r: r.requested_at, reverse=True)


@users_router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, actor: Actor = Depends(MANAGE_USERS),
                db: Session = Depends(get_db)):
    u = _get_user(db, user_id)
    ch = body.model_dump(exclude_unset=True)
    if u.id == actor.user.id and (("role" in ch and ch["role"] != u.role) or ch.get("is_active") is False):
        raise HTTPException(status.HTTP_409_CONFLICT, "No puede cambiar su propio rol ni desactivarse")
    losing_admin = u.role == Role.admin and u.is_active and (
        ("role" in ch and ch["role"] != Role.admin) or ch.get("is_active") is False)
    if losing_admin and _active_admins(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Debe quedar al menos un administrador activo")
    before = {"role": u.role.value, "is_active": u.is_active}
    for k, v in ch.items():
        setattr(u, k, v)
    closed = 0
    if ch.get("is_active") is False or ("role" in ch and ch["role"] != Role(before["role"])):
        closed = _revoke_sessions(db, u.id)  # el nuevo rol aplica desde el próximo acceso
    parts = []
    if "role" in ch and ch["role"].value != before["role"]:
        parts.append(f"rol {ROLE_LABEL[Role(before['role'])]} → {ROLE_LABEL[ch['role']]}")
    if "is_active" in ch and ch["is_active"] != before["is_active"]:
        parts.append("activado" if ch["is_active"] else "desactivado")
    if {"full_name", "department", "company", "job_title"} & ch.keys():
        parts.append("datos actualizados")
    audit.record(db, actor=actor, action="user.update", entity_type="user", entity_id=u.id,
                 summary=f"Usuario {u.email}: {', '.join(parts) or 'sin cambios'}"
                 + (f" ({closed} sesiones cerradas)" if closed else ""),
                 data={"before": before, "fields": sorted(ch)})
    db.commit()
    return UserOut.model_validate(u)


@users_router.post("/{user_id}/reset-password", status_code=204)
def reset_password(user_id: uuid.UUID, body: PasswordReset, actor: Actor = Depends(MANAGE_USERS),
                   db: Session = Depends(get_db)):
    u = _get_user(db, user_id)
    u.password_hash = hash_password(body.new_password)
    closed = _revoke_sessions(db, u.id)
    audit.record(db, actor=actor, action="user.password_reset", entity_type="user", entity_id=u.id,
                 summary=f"Contraseña de {u.email} restablecida ({closed} sesiones cerradas)")
    db.commit()


@users_router.post("/{user_id}/revoke-sessions")
def revoke_sessions(user_id: uuid.UUID, actor: Actor = Depends(MANAGE_USERS), db: Session = Depends(get_db)):
    u = _get_user(db, user_id)
    keep = actor.session.id if u.id == actor.user.id else None
    closed = _revoke_sessions(db, u.id, keep=keep)
    audit.record(db, actor=actor, action="user.revoke_sessions", entity_type="user", entity_id=u.id,
                 summary=f"Sesiones de {u.email} cerradas: {closed}")
    db.commit()
    return {"closed": closed}


@users_router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, actor: Actor = Depends(MANAGE_USERS),
                db: Session = Depends(get_db)):
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password),
                role=body.role, department=body.department, company=body.company, job_title=body.job_title)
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
