"""Contraseñas, sesiones, permisos y cifrado de credenciales."""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings
from .models import Role

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


# Hash ficticio para igualar tiempos cuando el usuario no existe.
_DUMMY_HASH = _ph.hash(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    verify_password(_DUMMY_HASH, password)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- permisos

class Perm:
    PRINTERS_VIEW = "printers:view"
    PRINTERS_MANAGE = "printers:manage"      # crear, editar, desactivar, conexiones
    PRINTERS_CONTROL = "printers:control"    # iniciar, pausar, cancelar (Fase 3)
    PRINTERS_TEST = "printers:test"          # probar conectividad
    INVENTORY_VIEW = "inventory:view"
    INVENTORY_MANAGE = "inventory:manage"    # bobinas, movimientos, reservas
    MATERIALS_MANAGE = "materials:manage"
    DASHBOARD_VIEW = "dashboard:view"
    AUDIT_VIEW = "audit:view"
    USERS_MANAGE = "users:manage"
    INTEGRATIONS_MANAGE = "integrations:manage"  # claves de API, MCP y conexiones salientes
    REQUESTS_CREATE = "requests:create"      # pedir impresiones y seguir las propias
    REQUESTS_WORK = "requests:work"          # ver la cola y avanzar fases de producción
    REQUESTS_MANAGE = "requests:manage"      # datos privados del solicitante, prioridad interna, aceptar/rechazar
    COSTS_MANAGE = "costs:manage"            # tarifas y costos por solicitud (privado)
    MAINTENANCE_LOG = "maintenance:log"      # registrar mantenimientos hechos
    MAINTENANCE_MANAGE = "maintenance:manage"  # definir tareas periódicas
    REPORTS_VIEW = "reports:view"


_ALL = {v for k, v in vars(Perm).items() if not k.startswith("_")}

ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.admin: set(_ALL),
    Role.production_manager: _ALL - {Perm.USERS_MANAGE},
    Role.operator: {
        Perm.PRINTERS_VIEW, Perm.PRINTERS_CONTROL, Perm.PRINTERS_TEST,
        Perm.INVENTORY_VIEW, Perm.INVENTORY_MANAGE, Perm.DASHBOARD_VIEW,
        Perm.REQUESTS_CREATE, Perm.REQUESTS_WORK, Perm.MAINTENANCE_LOG,
    },
    # Un solicitante no controla impresoras ni modifica inventario: solo pide y sigue lo suyo.
    Role.requester: {Perm.REQUESTS_CREATE},
    Role.viewer: {Perm.PRINTERS_VIEW, Perm.INVENTORY_VIEW, Perm.DASHBOARD_VIEW},
}


def has_perm(role: Role, perm: str) -> bool:
    return perm in ROLE_PERMISSIONS.get(role, set())


# Permisos que se pueden delegar a una clave de API / cliente MCP. Gestión de usuarios,
# integraciones y control de impresoras quedan fuera: una herramienta externa no puede
# crear cuentas, emitir nuevas claves ni mover una máquina.
API_KEY_SCOPES: dict[str, str] = {
    Perm.DASHBOARD_VIEW: "Leer el panel de operaciones",
    Perm.PRINTERS_VIEW: "Leer impresoras y su estado",
    Perm.INVENTORY_VIEW: "Leer inventario, bobinas y reservas",
    Perm.INVENTORY_MANAGE: "Reservar, liberar y registrar movimientos de material",
    Perm.AUDIT_VIEW: "Leer la bitácora de auditoría",
}

API_KEY_PREFIX = "hera_"


def new_api_key() -> tuple[str, str]:
    """Devuelve (prefijo público, clave completa). La clave solo se muestra una vez."""
    prefix = secrets.token_hex(4)
    return prefix, f"{API_KEY_PREFIX}{prefix}_{secrets.token_urlsafe(32)}"


# ---------------------------------------------------------------- cifrado

class CredentialVault:
    """Cifra las credenciales de las impresoras (p. ej. serie + check code)."""

    def __init__(self, key: str | None = None):
        key = key if key is not None else get_settings().secret_key
        if not key:
            raise RuntimeError("HERA_SECRET_KEY no está configurada; no se pueden guardar credenciales")
        self._f = Fernet(key.encode())

    def encrypt(self, data: dict) -> bytes:
        return self._f.encrypt(json.dumps(data).encode())

    def decrypt(self, blob: bytes) -> dict:
        try:
            return json.loads(self._f.decrypt(blob))
        except InvalidToken as exc:
            raise RuntimeError("No se pudieron descifrar las credenciales (clave distinta)") from exc


# ---------------------------------------------------------------- límite de intentos

class LoginRateLimiter:
    """Límite en memoria por clave (IP + correo). Suficiente para una instalación local
    de un solo proceso; con varios procesos debe moverse a PostgreSQL o Redis."""

    def __init__(self, max_attempts: int, window_s: int):
        self.max_attempts = max_attempts
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key: str, now: float) -> deque[float]:
        q = self._hits[key]
        while q and now - q[0] > self.window_s:
            q.popleft()
        return q

    def blocked(self, key: str, limit: int | None = None) -> bool:
        with self._lock:
            return len(self._trim(key, time.monotonic())) >= (self.max_attempts if limit is None else limit)

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._trim(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
