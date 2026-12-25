"""Conexiones salientes de HERA: API REST, servidores MCP y webhooks.

Protecciones (SSRF):
- Solo http/https, sin credenciales en la URL.
- Se resuelve el nombre y se rechaza cualquier dirección de loopback, enlace local
  (incluye 169.254.169.254 de metadatos en la nube), multicast, reservada o sin especificar.
- Las direcciones privadas (LAN) solo se aceptan si HERA_OUTBOUND_ALLOW_PRIVATE=true.
- Hacia Internet se exige HTTPS. No se siguen redirecciones. Tiempo y tamaño de respuesta limitados.
Limitación conocida: entre la validación DNS y la conexión podría cambiar la resolución
(DNS rebinding). Se mitiga revalidando en cada llamada; para eliminarlo del todo, usar
un proxy de salida con lista blanca.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import posixpath
import re
import socket
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from ..config import get_settings
from ..models import Integration, IntegrationAuth
from ..security import CredentialVault

USER_AGENT = "HERA-SIRYNIX/0.2"


class OutboundError(Exception):
    pass


class BlockedDestination(OutboundError):
    pass


def _resolve(host: str) -> list[ipaddress._BaseAddress]:
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise OutboundError(f"No se pudo resolver {host}") from exc
    return list({ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos})


def check_url(url: str, *, allow_private: bool | None = None, resolver=_resolve) -> str:
    """Valida la URL de destino. Devuelve la URL normalizada o lanza BlockedDestination."""
    if allow_private is None:
        allow_private = get_settings().outbound_allow_private
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https"):
        raise BlockedDestination("Solo se permiten URLs http o https")
    if parts.username or parts.password:
        raise BlockedDestination("No incluya usuario ni contraseña en la URL; use el campo de secreto")
    if not parts.hostname:
        raise BlockedDestination("La URL no tiene servidor")
    addrs = resolver(parts.hostname)
    if not addrs:
        raise BlockedDestination("El servidor no resuelve a ninguna dirección")
    any_private = False
    for a in addrs:
        a = getattr(a, "ipv4_mapped", None) or a
        if a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved:
            raise BlockedDestination(f"Destino no permitido ({a})")
        if a.is_private or not a.is_global:
            any_private = True
    if any_private and not allow_private:
        raise BlockedDestination("Destino en red privada; habilite HERA_OUTBOUND_ALLOW_PRIVATE para la LAN")
    if not any_private and parts.scheme != "https":
        raise BlockedDestination("Hacia Internet solo se permite HTTPS")
    return parts.geturl()


def _secret(integ: Integration) -> str | None:
    if not integ.secret_encrypted:
        return None
    return CredentialVault().decrypt(integ.secret_encrypted).get("secret")


def auth_headers(integ: Integration) -> dict[str, str]:
    secret = _secret(integ)
    if integ.auth_type == IntegrationAuth.bearer and secret:
        return {"Authorization": f"Bearer {secret}"}
    if integ.auth_type == IntegrationAuth.header and secret and integ.auth_header_name:
        return {integ.auth_header_name: secret}
    return {}


@dataclass
class CallResult:
    ok: bool
    status_code: int | None
    duration_ms: int
    body: Any = None
    error: str | None = None


def _read_limited(resp: httpx.Response, limit: int) -> bytes:
    data = b""
    for chunk in resp.iter_bytes():
        data += chunk
        if len(data) > limit:
            raise OutboundError(f"La respuesta supera el límite de {limit} bytes")
    return data


def origin(url: str) -> tuple[str, str, int | None]:
    """Esquema, servidor y puerto efectivos de una URL."""
    p = urlsplit(url)
    return p.scheme.lower(), (p.hostname or "").lower(), p.port or {"http": 80, "https": 443}.get(p.scheme.lower())


def _inside(base: str, target: str) -> bool:
    """¿`target` queda en el mismo origen y bajo la carpeta de `base`? Comparar solo el
    principio del texto dejaría pasar https://a.com.otro.com o https://a.com@otro.com.
    «%2e» equivale a un punto en la ruta; «%2F» no es separador y se deja como dato."""
    b, t = urlsplit(base), urlsplit(target)
    if t.username or t.password or origin(base) != origin(target):
        return False
    path = posixpath.normpath(re.sub("%2e", ".", t.path, flags=re.I) or "/")
    folder = b.path.rstrip("/")
    return path == folder or path.startswith(folder + "/") or not folder


def http_call(integ: Integration, method: str, path: str = "", *, json_body: Any = None,
              transport: httpx.BaseTransport | None = None, extra_headers: dict | None = None,
              content: bytes | None = None) -> CallResult:
    """Llama a la API externa. `path` es relativo a la URL base y no puede salir de ella."""
    settings = get_settings()
    base = integ.base_url if integ.base_url.endswith("/") else integ.base_url + "/"
    target = urljoin(base, path.lstrip("/")) if path else integ.base_url
    if not _inside(base, target):
        raise BlockedDestination("La ruta debe quedar dentro de la URL base de la conexión")
    if transport is None:
        check_url(target)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **auth_headers(integ), **(extra_headers or {})}
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=settings.outbound_timeout_s, follow_redirects=False, transport=transport) as c:
            with c.stream(method.upper(), target, headers=headers, json=json_body if content is None else None,
                          content=content) as resp:
                raw = _read_limited(resp, settings.outbound_max_response_bytes)
                code = resp.status_code
                ctype = resp.headers.get("content-type", "")
    except (httpx.HTTPError, OutboundError) as exc:
        return CallResult(False, None, int((time.monotonic() - t0) * 1000), error=str(exc)[:300] or type(exc).__name__)
    ms = int((time.monotonic() - t0) * 1000)
    body: Any
    if "json" in ctype:
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw[:2000].decode(errors="replace")
    else:
        body = raw[:2000].decode(errors="replace")
    ok = 200 <= code < 300
    return CallResult(ok, code, ms, body=body, error=None if ok else f"HTTP {code}")


# ---------------------------------------------------------------- webhooks

def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def send_webhook(integ: Integration, event: str, payload: dict, *,
                 transport: httpx.BaseTransport | None = None) -> CallResult:
    delivery = str(uuid.uuid4())
    ts = str(int(datetime.now(UTC).timestamp()))
    body = json.dumps({"id": delivery, "event": event, "created_at": datetime.now(UTC).isoformat(),
                       "data": payload}, default=str, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Hera-Event": event, "X-Hera-Delivery": delivery,
               "X-Hera-Timestamp": ts}
    secret = _secret(integ)
    if secret:
        headers["X-Hera-Signature"] = sign(secret, ts, body)
    # El secreto del webhook firma; no se envía como cabecera de autenticación.
    saved = integ.auth_type
    integ.auth_type = IntegrationAuth.none
    try:
        return http_call(integ, "POST", "", content=body, extra_headers=headers, transport=transport)
    finally:
        integ.auth_type = saved


# ---------------------------------------------------------------- cliente MCP

async def _mcp_session(integ: Integration, fn, *, http_client=None):
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    settings = get_settings()
    if http_client is None:
        check_url(integ.base_url)
        http_client = httpx2.AsyncClient(headers={"User-Agent": USER_AGENT, **auth_headers(integ)},
                                         timeout=settings.outbound_timeout_s)
    async with http_client:
        async with Client(streamable_http_client(integ.base_url, http_client=http_client),
                          read_timeout_seconds=settings.outbound_timeout_s) as client:
            return await fn(client)


def _tool_dict(t) -> dict:
    return {"name": t.name, "title": getattr(t, "title", None), "description": (t.description or "")[:500],
            "input_schema": t.input_schema if hasattr(t, "input_schema") else getattr(t, "inputSchema", None)}


async def mcp_list_tools(integ: Integration, *, http_client=None) -> list[dict]:
    async def run(client):
        res = await client.list_tools()
        return [_tool_dict(t) for t in res.tools]
    return await _mcp_session(integ, run, http_client=http_client)


async def mcp_call_tool(integ: Integration, tool: str, arguments: dict, *, http_client=None) -> dict:
    async def run(client):
        res = await client.call_tool(tool, arguments)
        content = []
        for c in res.content:
            if getattr(c, "type", None) == "text":
                content.append({"type": "text", "text": c.text[:20000]})
            else:
                content.append({"type": getattr(c, "type", "desconocido")})
        structured = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
        return {"is_error": bool(getattr(res, "is_error", getattr(res, "isError", False))),
                "content": content, "structured": structured}
    return await _mcp_session(integ, run, http_client=http_client)
