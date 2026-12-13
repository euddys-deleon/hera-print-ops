"""Adaptador Flashforge Adventurer 5M / 5M Pro / AD5X (API HTTP local, puerto 8898).

Fuente: documentación comunitaria Parallel-7/flashforge-api-docs y el host Flashforge de
OrcaSlicer (src/slic3r/Utils/Flashforge.cpp). Flashforge no publica esta API oficialmente.
Estado: probado solo contra respuestas de ejemplo de la documentación. NO verificado en
hardware. Cada capacidad se marca como verificada en una máquina concreta solo después de
que una llamada real tenga éxito.

En Fase 1 solo se usan lecturas (`/detail`). Subir, iniciar, pausar y cancelar se
implementan en Fase 3, a través del gateway local.
"""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

import httpx

DEFAULT_PORT = 8898
DISCOVERY_PORT = 48899
CAMERA_PORT = 8080


class FlashforgeError(Exception):
    """Error genérico del adaptador."""


class PrinterOffline(FlashforgeError):
    pass


class AuthError(FlashforgeError):
    pass


class LanModeRequired(FlashforgeError):
    """Firmware 3.1.3–5.1.4 en modo nube: hay que activar 'solo LAN' en la impresora."""


class UnexpectedResponse(FlashforgeError):
    pass


# Estados de la API → estados de HERA. Lo desconocido se informa como desconocido.
STATE_MAP = {
    "ready": "available",
    "busy": "preparing",
    "calibrate_doing": "preparing",
    "heating": "preparing",
    "sending": "preparing",
    "unzipping": "preparing",
    "cloud_slicing": "preparing",
    "printing": "printing",
    "working": "printing",
    "pausing": "paused",
    "paused": "paused",
    "canceling": "finishing",
    "cancel": "completed",
    "completed": "completed",
    "error": "error",
}


@dataclass
class PrinterSnapshot:
    """Instantánea normalizada. Todos los valores provienen de la respuesta real."""

    state: str
    raw_state: str
    observed_at: str
    file_name: str | None = None
    progress: float | None = None          # 0.0 – 1.0
    layer: int | None = None
    total_layers: int | None = None
    elapsed_s: int | None = None
    remaining_s: int | None = None         # ya es el restante; no restar elapsed
    nozzle_temp: float | None = None
    nozzle_target: float | None = None
    bed_temp: float | None = None
    bed_target: float | None = None
    chamber_temp: float | None = None
    job_weight_estimate_g: float | None = None   # estimación del archivo, no medición
    camera_url: str | None = None
    firmware_version: str | None = None
    error_code: str | None = None
    job_outcome: str | None = None
    source: str = "flashforge_http"
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _num(d: dict, key: str) -> float | None:
    v = d.get(key)
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _int(d: dict, key: str) -> int | None:
    v = _num(d, key)
    return int(v) if v is not None else None


def normalize_detail(detail: dict, observed_at: datetime | None = None) -> PrinterSnapshot:
    raw = str(detail.get("status", "")).strip().lower()
    state = STATE_MAP.get(raw, "unknown")
    printing_like = state in ("printing", "paused", "preparing", "finishing")
    progress = _num(detail, "printProgress")
    if progress is not None:
        progress = max(0.0, min(1.0, progress))
    weight = _num(detail, "estimatedRightWeight")
    left_weight = _num(detail, "estimatedLeftWeight")
    if weight is not None and left_weight:
        weight += left_weight
    snap = PrinterSnapshot(
        state=state,
        raw_state=raw,
        observed_at=(observed_at or datetime.now(UTC)).isoformat(),
        file_name=(detail.get("printFileName") or None) if printing_like or state == "completed" else None,
        progress=progress if printing_like or state == "completed" else None,
        layer=_int(detail, "printLayer") if printing_like else None,
        total_layers=_int(detail, "targetPrintLayer") if printing_like else None,
        elapsed_s=_int(detail, "printDuration") if printing_like else None,
        # El firmware congela el restante en pausa/calentamiento: solo es fiable imprimiendo.
        remaining_s=_int(detail, "estimatedTime") if state == "printing" else None,
        nozzle_temp=_num(detail, "rightTemp"),
        nozzle_target=_num(detail, "rightTargetTemp"),
        bed_temp=_num(detail, "platTemp"),
        bed_target=_num(detail, "platTargetTemp"),
        chamber_temp=_num(detail, "chamberTemp"),
        job_weight_estimate_g=weight if weight and printing_like else None,
        camera_url=detail.get("cameraStreamUrl") or None,
        firmware_version=detail.get("firmwareVersion") or None,
        error_code=str(detail.get("errorCode")) if detail.get("errorCode") not in (None, "", 0, "0") else None,
        job_outcome="cancelled" if raw == "cancel" else ("completed" if raw == "completed" else None),
    )
    return snap


class FlashforgeClient:
    def __init__(self, host: str, serial_number: str, check_code: str, *, port: int = DEFAULT_PORT,
                 timeout: float = 5.0, transport: httpx.BaseTransport | None = None):
        if not host or not serial_number or not check_code:
            raise FlashforgeError("Se requieren IP, número de serie y check code")
        self._auth = {"serialNumber": serial_number, "checkCode": check_code}
        self._client = httpx.Client(base_url=f"http://{host}:{port}", timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _post(self, path: str, extra: dict | None = None) -> dict:
        body = dict(self._auth)
        if extra:
            body.update(extra)
        try:
            resp = self._client.post(path, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as exc:
            raise PrinterOffline(f"Sin respuesta de la impresora: {exc.__class__.__name__}") from exc
        if resp.status_code == 404:
            raise UnexpectedResponse(f"El firmware no ofrece {path} (HTTP 404)")
        try:
            data = resp.json()
        except ValueError as exc:
            raise UnexpectedResponse("Respuesta no es JSON") from exc
        code = data.get("code")
        if code == 0:
            return data
        msg = str(data.get("message", ""))
        if code == -2:
            raise LanModeRequired("La impresora requiere modo 'solo LAN' para la API local")
        if code == 1 or "different" in msg.lower():
            raise AuthError("Número de serie o check code incorrecto")
        raise UnexpectedResponse(f"Código {code}: {msg}")

    def detail(self) -> PrinterSnapshot:
        data = self._post("/detail")
        detail = data.get("detail")
        if not isinstance(detail, dict):
            raise UnexpectedResponse("La respuesta no contiene 'detail'")
        return normalize_detail(detail)

    def product(self) -> dict:
        return self._post("/product").get("product", {})


# ---------------------------------------------------------------- descubrimiento UDP

@dataclass
class DiscoveredPrinter:
    name: str
    serial_number: str
    ip: str
    tcp_port: int
    http_port: int
    pid: int
    lan_only_mode: bool | None


def parse_discovery_packet(packet: bytes, ip: str) -> DiscoveredPrinter | None:
    """Respuesta UDP de la familia 5M/AD5X: 276 bytes (fw 3.x) o 280 (fw 5.x)."""
    if len(packet) < 0x114:
        return None
    name = packet[0:128].split(b"\x00", 1)[0].decode("ascii", "replace").strip()
    tcp_port, _vid, pid, _status, _ptype, http_port = struct.unpack(">HHHHHH", packet[0x84:0x90])
    connect_mode = packet[0x90]
    serial = packet[0x92:0x92 + 128].split(b"\x00", 1)[0].decode("ascii", "replace").strip()
    if not name and not serial:
        return None
    return DiscoveredPrinter(
        name=name, serial_number=serial, ip=ip, tcp_port=tcp_port, http_port=http_port or DEFAULT_PORT,
        pid=pid, lan_only_mode={0: True, 1: False}.get(connect_mode),
    )
