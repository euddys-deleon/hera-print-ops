from __future__ import annotations

import ipaddress
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .clock import local_date
from .models import (
    Capability,
    CapabilityState,
    ConnectionStatus,
    ConnectorType,
    IntegrationAuth,
    IntegrationKind,
    MovementKind,
    OperationalStatus,
    PrinterKind,
    LaserOperation,
    MaintenanceKind,
    ProjectStatus,
    RequestPriority,
    RequestProcess,
    RequestStatus,
    ReservationStatus,
    Role,
    SpoolStatus,
)

Name = Annotated[str, Field(min_length=1, max_length=80)]
HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class Patch(BaseModel):
    """Edición parcial. Omitir un campo lo deja igual; enviarlo vacío (null) solo vale
    para los opcionales. Los de `_required` se rechazan aquí, no con un error de la base."""

    _required: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def _no_nulls(self):
        empty = [f for f in self._required if f in self.model_fields_set and getattr(self, f) is None]
        if empty:
            raise ValueError(f"No puede quedar vacío: {', '.join(empty)}")
        return self


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth

class LoginIn(BaseModel):
    # Correo completo o nombre de usuario (la parte antes de la @ del correo).
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    department: str | None
    company: str | None = None
    job_title: str | None = None
    is_active: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    active_sessions: int | None = None


class UserUpdate(Patch):
    _required = ("full_name", "role", "is_active")

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None
    department: str | None = Field(default=None, max_length=120)
    company: str | None = Field(default=None, max_length=160)
    job_title: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None


class PasswordReset(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    company: str = Field(min_length=2, max_length=160)
    job_title: str = Field(min_length=2, max_length=120)
    department: str = Field(min_length=2, max_length=120)

    @field_validator("full_name", "company", "job_title", "department")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("demasiado corto")
        return v


class RecoveryIn(BaseModel):
    # Correo o usuario, igual que en el acceso.
    email: str = Field(min_length=1, max_length=254)


class RecoveryRequestOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    requested_at: datetime


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str
    expires_at: datetime
    permissions: list[str]
    access_token: str | None = None  # solo para clientes que piden token Bearer


class UserCreate(BaseModel):
    email: EmailStr
    full_name: Annotated[str, Field(min_length=2, max_length=120)]
    password: Annotated[str, Field(min_length=12, max_length=256)]
    role: Role
    department: str | None = Field(default=None, max_length=120)
    company: str | None = Field(default=None, max_length=160)
    job_title: str | None = Field(default=None, max_length=120)


# ---------------------------------------------------------------- impresoras

def _validate_ip(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    ip = ipaddress.ip_address(v)
    # Las impresoras solo se registran en redes privadas: nunca se exponen a Internet.
    # Loopback y enlace local (169.254.x.x, metadatos de la nube) son el propio servidor, no una máquina.
    if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError("La IP de la impresora debe ser de una red privada (LAN)")
    return str(ip)


class PrinterCredentials(BaseModel):
    serial_number: Annotated[str, Field(min_length=3, max_length=80)]
    check_code: Annotated[str, Field(min_length=4, max_length=64)]


class PrinterBase(BaseModel):
    name: Name
    manufacturer: Name
    model: Name
    serial_number: str | None = Field(default=None, max_length=80)
    asset_tag: str | None = Field(default=None, max_length=40)
    kind: PrinterKind
    connector: ConnectorType
    ip_address: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    protocol: str | None = Field(default=None, max_length=32)
    build_x_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    build_y_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    build_z_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    color_channels: int = Field(default=1, ge=1, le=16)
    has_camera: bool = False
    technologies: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=20)
    compatible_materials: list[Annotated[str, Field(max_length=24)]] = Field(default_factory=list, max_length=40)
    specs: dict = Field(default_factory=dict)
    commissioned_on: date | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("ip_address")
    @classmethod
    def _check_ip(cls, v: str | None) -> str | None:
        return _validate_ip(v)


class PrinterCreate(PrinterBase):
    credentials: PrinterCredentials | None = None


class PrinterUpdate(Patch):
    _required = ("name", "manufacturer", "model", "color_channels", "has_camera", "technologies",
                 "compatible_materials", "specs", "operational_status")

    name: Name | None = None
    manufacturer: Name | None = None
    model: Name | None = None
    serial_number: str | None = Field(default=None, max_length=80)
    asset_tag: str | None = Field(default=None, max_length=40)
    ip_address: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    protocol: str | None = Field(default=None, max_length=32)
    build_x_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    build_y_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    build_z_mm: Decimal | None = Field(default=None, gt=0, le=10000)
    color_channels: int | None = Field(default=None, ge=1, le=16)
    has_camera: bool | None = None
    technologies: list[str] | None = None
    compatible_materials: list[str] | None = None
    specs: dict | None = None
    commissioned_on: date | None = None
    notes: str | None = Field(default=None, max_length=4000)
    operational_status: OperationalStatus | None = None
    credentials: PrinterCredentials | None = None

    @field_validator("ip_address")
    @classmethod
    def _check_ip(cls, v: str | None) -> str | None:
        return _validate_ip(v)


class CapabilityOut(ORM):
    capability: Capability
    state: CapabilityState
    checked_at: datetime | None
    evidence: str | None


class ChannelOut(ORM):
    index: int
    spool_id: uuid.UUID | None


class PrinterOut(ORM):
    id: uuid.UUID
    name: str
    manufacturer: str
    model: str
    serial_number: str | None
    asset_tag: str | None
    kind: PrinterKind
    connector: ConnectorType
    ip_address: str | None
    port: int | None
    protocol: str | None
    build_x_mm: Decimal | None
    build_y_mm: Decimal | None
    build_z_mm: Decimal | None
    color_channels: int
    has_camera: bool
    technologies: list[str]
    compatible_materials: list[str]
    specs: dict
    commissioned_on: date | None
    notes: str | None
    operational_status: OperationalStatus
    connection_status: ConnectionStatus
    last_checked_at: datetime | None
    last_seen_at: datetime | None
    last_snapshot: dict | None
    firmware_version: str | None
    has_credentials: bool
    display_state: str
    capabilities: list[CapabilityOut]
    channels: list[ChannelOut]
    created_at: datetime


class ConnectionTestOut(BaseModel):
    ok: bool
    connection_status: ConnectionStatus
    message: str
    snapshot: dict | None = None


class ChannelAssign(BaseModel):
    spool_id: uuid.UUID | None


# ---------------------------------------------------------------- materiales e inventario

class MaterialTypeIn(BaseModel):
    code: Annotated[str, Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9+\-_. ]+$")]
    name: Annotated[str, Field(min_length=2, max_length=80)]
    density_g_cm3: Decimal | None = Field(default=None, gt=0, le=30)
    min_stock_g: Decimal | None = Field(default=None, ge=0, le=1_000_000)


class MaterialTypeOut(ORM):
    id: int
    code: str
    name: str
    density_g_cm3: Decimal | None
    min_stock_g: Decimal | None
    is_active: bool


class SpoolCreate(BaseModel):
    brand: Annotated[str, Field(min_length=1, max_length=80)]
    material_type_id: int
    color_name: Annotated[str, Field(min_length=1, max_length=60)]
    color_hex: HexColor | None = None
    initial_net_weight_g: Decimal = Field(gt=0, le=50000)
    empty_spool_weight_g: Decimal | None = Field(default=None, ge=0, le=5000)
    purchase_price: Decimal = Field(ge=0, le=10_000_000)
    purchased_on: date | None = None
    supplier: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=80)
    low_stock_threshold_g: Decimal | None = Field(default=None, ge=0, le=50000)
    compatible_printer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    notes: str | None = Field(default=None, max_length=4000)


class SpoolUpdate(Patch):
    """Campos descriptivos. El peso y el precio no se editan: se corrigen con movimientos."""

    _required = ("brand", "color_name", "status")

    brand: str | None = Field(default=None, min_length=1, max_length=80)
    color_name: str | None = Field(default=None, min_length=1, max_length=60)
    color_hex: HexColor | None = None
    empty_spool_weight_g: Decimal | None = Field(default=None, ge=0, le=5000)
    supplier: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=80)
    low_stock_threshold_g: Decimal | None = Field(default=None, ge=0, le=50000)
    compatible_printer_ids: list[uuid.UUID] | None = None
    notes: str | None = Field(default=None, max_length=4000)
    status: SpoolStatus | None = None


class SpoolOut(BaseModel):
    id: uuid.UUID
    code: str
    brand: str
    material_type: MaterialTypeOut
    color_name: str
    color_hex: str | None
    initial_net_weight_g: Decimal
    empty_spool_weight_g: Decimal | None
    purchase_price: Decimal
    currency: str
    cost_per_g: Decimal
    purchased_on: date | None
    supplier: str | None
    location: str | None
    status: SpoolStatus
    compatible_printer_ids: list[uuid.UUID]
    notes: str | None
    remaining_g: Decimal
    reserved_g: Decimal
    available_g: Decimal
    remaining_value: Decimal
    low_stock_threshold_g: Decimal
    is_low: bool
    created_at: datetime


class MovementIn(BaseModel):
    kind: MovementKind
    grams: Decimal = Field(ge=-50000, le=50000, description="Positivo; en ajustes lleva signo")
    reason: str | None = Field(default=None, max_length=300)


class WeighIn(BaseModel):
    """Ajuste por pesaje: peso bruto en báscula menos peso de la bobina vacía."""

    gross_weight_g: Decimal = Field(gt=0, le=60000)
    reason: str | None = Field(default=None, max_length=300)


class MovementOut(ORM):
    id: int
    spool_id: uuid.UUID
    kind: MovementKind
    quantity_g: Decimal
    unit_cost: Decimal
    reason: str | None
    reference_type: str | None
    reference_id: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class ReservationIn(BaseModel):
    spool_id: uuid.UUID
    grams: Decimal = Field(gt=0, le=50000)
    reference_type: str | None = Field(default=None, max_length=32)
    reference_id: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=300)


class ReservationOut(ORM):
    id: uuid.UUID
    spool_id: uuid.UUID
    grams: Decimal
    status: ReservationStatus
    reference_type: str | None
    reference_id: str | None
    note: str | None
    created_at: datetime
    closed_at: datetime | None


class ConsumeIn(BaseModel):
    actual_grams: Decimal = Field(gt=0, le=50000)
    reason: str | None = Field(default=None, max_length=300)


class AuditOut(ORM):
    id: int
    at: datetime
    user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str | None
    summary: str


# ---------------------------------------------------------------- integraciones

class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    scopes: list[str] = Field(min_length=1, max_length=10)
    expires_in_days: int | None = Field(default=90, ge=1, le=365)


class ApiKeyOut(ORM):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str


class IntegrationIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: IntegrationKind
    base_url: str = Field(min_length=8, max_length=500)
    auth_type: IntegrationAuth = IntegrationAuth.none
    auth_header_name: str | None = Field(default=None, max_length=60, pattern=r"^[A-Za-z0-9-]+$")
    secret: str | None = Field(default=None, max_length=2000)
    events: list[str] = Field(default_factory=list, max_length=20)
    enabled: bool = True


class IntegrationUpdate(Patch):
    _required = ("name", "base_url", "auth_type", "events", "enabled")

    name: str | None = Field(default=None, min_length=2, max_length=80)
    base_url: str | None = Field(default=None, min_length=8, max_length=500)
    auth_type: IntegrationAuth | None = None
    auth_header_name: str | None = Field(default=None, max_length=60, pattern=r"^[A-Za-z0-9-]+$")
    secret: str | None = Field(default=None, max_length=2000)  # "" borra el secreto
    events: list[str] | None = Field(default=None, max_length=20)
    enabled: bool | None = None


class IntegrationOut(ORM):
    id: uuid.UUID
    name: str
    kind: IntegrationKind
    base_url: str
    auth_type: IntegrationAuth
    auth_header_name: str | None
    has_secret: bool = False
    events: list[str]
    enabled: bool
    last_test_at: datetime | None
    last_test_ok: bool | None
    last_test_detail: str | None
    tools_cache: list | None
    created_at: datetime


class IntegrationCallIn(BaseModel):
    # API REST
    method: str = Field(default="GET", pattern=r"^(GET|POST|PUT|PATCH|DELETE)$")
    path: str = Field(default="", max_length=300)
    body: dict | list | None = None
    # MCP
    tool: str | None = Field(default=None, max_length=120)
    arguments: dict = Field(default_factory=dict)


_SYNC_PATH = r"^[\w\-]+(\.[\w\-]+)*$"


class RequestSyncIn(BaseModel):
    """Configuración de sincronización de solicitudes con una API externa."""
    enabled: bool = True
    interval_minutes: int = Field(default=5, ge=1, le=1440)
    import_new: bool = True
    list_path: str = Field(min_length=1, max_length=300)
    items_path: str | None = Field(default=None, max_length=120, pattern=_SYNC_PATH)
    fields: dict[str, str] = Field(default_factory=dict)
    filter_field: str | None = Field(default=None, max_length=120, pattern=_SYNC_PATH)
    filter_values: list[str] = Field(default_factory=list, max_length=20)
    status_in: dict[str, RequestStatus] = Field(default_factory=dict)
    status_out: dict[RequestStatus, str] = Field(default_factory=dict)
    push_method: str = Field(default="PATCH", pattern=r"^(PATCH|PUT|POST)$")
    push_path: str = Field(min_length=1, max_length=300)
    push_body: dict | list = Field(default_factory=lambda: {"status": "{{status}}"})

    @model_validator(mode="after")
    def _check(self):
        import json
        import re

        for p in (self.list_path, self.push_path):
            if "://" in p or p.strip().startswith("//") or ".." in p:
                raise ValueError("Las rutas son relativas a la URL base de la conexión (sin «://» ni «..»)")
        if "{id}" not in self.push_path:
            raise ValueError("La ruta de envío debe incluir {id} (el identificador en la herramienta)")
        allowed = {"id", "status", "title", "description", "quantity", "color", "material", "width_mm",
                   "depth_mm", "height_mm", "needed_by", "requester"}
        unknown = set(self.fields) - allowed
        if unknown:
            raise ValueError(f"Campos desconocidos: {', '.join(sorted(unknown))}")
        if not self.fields.get("id") or not self.fields.get("status"):
            raise ValueError("Indique dónde están el identificador y el estado de cada solicitud")
        for k, v in self.fields.items():
            if v and (len(v) > 120 or not re.fullmatch(_SYNC_PATH, v)):
                raise ValueError(f"Ruta no válida para «{k}»: use nombres separados por puntos")
        self.fields = {k: v for k, v in self.fields.items() if v}
        if self.filter_field and not self.filter_values:
            raise ValueError("Indique qué valores del filtro corresponden a impresión 3D")
        if len(self.status_in) > 60 or len(self.status_out) > 20:
            raise ValueError("Demasiados valores de estado")
        for k, v in list(self.status_in.items()) + [(k.value, v) for k, v in self.status_out.items()]:
            if not str(k).strip() or len(str(k)) > 120 or len(str(v)) > 120:
                raise ValueError("Cada valor de estado debe tener entre 1 y 120 caracteres")
        if len(json.dumps(self.push_body)) > 4000:
            raise ValueError("La plantilla de envío supera 4000 caracteres")
        return self


class RequestSyncOut(ORM):
    integration_id: uuid.UUID
    enabled: bool
    interval_minutes: int
    import_new: bool
    list_path: str
    items_path: str | None
    fields: dict[str, str]
    filter_field: str | None
    filter_values: list[str]
    status_in: dict[str, str]
    status_out: dict[str, str]
    push_method: str
    push_path: str
    push_body: dict | list
    last_run_at: datetime | None
    last_ok: bool | None
    last_detail: str | None
    last_counts: dict | None
    pending: int = 0
    failing: int = 0
    linked: int = 0


class SyncLinkOut(BaseModel):
    request_id: uuid.UUID
    code: str
    title: str
    status: RequestStatus
    external_id: str
    external_status: str | None
    external_requester: str | None
    pushed_status: str | None
    push_pending: bool
    push_attempts: int
    last_error: str | None
    last_pulled_at: datetime | None
    last_pushed_at: datetime | None


class ExternalRefOut(BaseModel):
    integration_name: str
    external_id: str
    external_requester: str | None
    push_pending: bool
    last_error: str | None


class DeliveryOut(ORM):
    id: int
    action: str
    ok: bool
    status_code: int | None
    duration_ms: int | None
    error: str | None
    created_at: datetime


# ---------------------------------------------------------------- solicitudes

Mm = Annotated[Decimal, Field(gt=0, le=5000, max_digits=6, decimal_places=1)]


class RequestCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    width_mm: Mm | None = None
    depth_mm: Mm | None = None
    height_mm: Mm | None = None
    color: str = Field(min_length=1, max_length=80)
    material: str | None = Field(default=None, max_length=40)
    quantity: int = Field(ge=1, le=10000)
    priority: RequestPriority = RequestPriority.normal
    needed_by: date | None = None
    process: RequestProcess = RequestProcess.print_3d
    laser_operation: LaserOperation | None = None

    @field_validator("title", "color", mode="before")
    @classmethod
    def _trim(cls, v):
        # Sin espacios sobrantes; un texto de solo espacios no cumple la longitud mínima.
        return " ".join(v.split()) if isinstance(v, str) else v

    @field_validator("needed_by")
    @classmethod
    def _not_past(cls, v: date | None) -> date | None:
        if v is not None and v < local_date():
            raise ValueError("La fecha en que lo necesita ya pasó")
        return v

    @model_validator(mode="after")
    def _laser(self):
        if self.process == RequestProcess.laser and self.laser_operation is None:
            raise ValueError("Para láser indique si es corte, grabado o ambos")
        if self.process != RequestProcess.laser:
            self.laser_operation = None
        return self


class RequestFileOut(ORM):
    id: uuid.UUID
    filename: str
    kind: str
    content_type: str
    size: int
    created_at: datetime


class RequestEventOut(ORM):
    at: datetime
    status: RequestStatus
    note: str | None


class RequesterOut(ORM):
    """Datos privados del solicitante: solo para quien gestiona solicitudes."""
    id: uuid.UUID
    full_name: str
    email: str
    company: str | None
    job_title: str | None
    department: str | None


class RequestOut(BaseModel):
    id: uuid.UUID
    number: int
    code: str
    title: str
    description: str | None
    width_mm: Decimal | None
    depth_mm: Decimal | None
    height_mm: Decimal | None
    color: str
    material: str | None
    quantity: int
    priority: RequestPriority
    needed_by: date | None
    status: RequestStatus
    status_note: str | None
    progress_pct: int
    overall_pct: int | None       # avance según la fase (no es una medición de la impresora)
    ahead: int | None             # solicitudes por delante en la cola
    printer_name: str | None
    created_at: datetime
    updated_at: datetime
    files: list[RequestFileOut]
    events: list[RequestEventOut]
    process: RequestProcess = RequestProcess.print_3d
    laser_operation: LaserOperation | None = None
    project_id: uuid.UUID | None = None
    project_name: str | None = None
    requester_name: str | None = None
    # Solo con permiso de gestión:
    cost: CostOut | None = None
    external: ExternalRefOut | None = None  # origen en una herramienta conectada (solo gestión)
    requester: RequesterOut | None = None
    internal_priority: int | None = None
    internal_notes: str | None = None
    is_mine: bool = False                   # la pidió quien consulta


class RequestStatusChange(BaseModel):
    status: RequestStatus
    note: str | None = Field(default=None, max_length=500)
    progress_pct: int | None = Field(default=None, ge=0, le=100)
    printer_id: uuid.UUID | None = None


class RequestProgress(BaseModel):
    progress_pct: int = Field(ge=0, le=100)


class RequestInternal(BaseModel):
    internal_priority: int | None = Field(default=None, ge=-100, le=100)
    internal_notes: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------- costos

Hours = Annotated[Decimal, Field(ge=0, le=10000, max_digits=7, decimal_places=2)]
Grams = Annotated[Decimal, Field(ge=0, le=1000000, max_digits=8, decimal_places=1)]


class CostSettingsIO(ORM):
    machine_hour_rate: Annotated[Decimal, Field(ge=0, le=100000, decimal_places=2)]
    laser_hour_rate: Annotated[Decimal, Field(ge=0, le=100000, decimal_places=2)]
    labor_hour_rate: Annotated[Decimal, Field(ge=0, le=100000, decimal_places=2)]
    overhead_pct: Annotated[Decimal, Field(ge=0, le=500, decimal_places=2)]


class CostBreakdown(BaseModel):
    grams: Decimal | None
    machine_hours: Decimal | None
    labor_hours: Decimal | None
    material: Decimal | None
    machine: Decimal | None
    labor: Decimal | None
    overhead: Decimal | None
    total: Decimal | None
    missing: list[str]          # datos que faltan para un total completo


class CostOut(BaseModel):
    cost_per_gram: Decimal | None
    cost_per_gram_source: str | None
    cost_spool_id: uuid.UUID | None
    estimated: CostBreakdown
    actual: CostBreakdown


class RequestCostIn(BaseModel):
    cost_spool_id: uuid.UUID | None = None
    est_grams: Grams | None = None
    est_machine_hours: Hours | None = None
    est_labor_hours: Hours | None = None
    actual_grams: Grams | None = None
    actual_machine_hours: Hours | None = None
    actual_labor_hours: Hours | None = None


# ---------------------------------------------------------------- proyectos

class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    client: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    due_date: date | None = None
    status: ProjectStatus = ProjectStatus.active


class ProjectOut(ORM):
    id: uuid.UUID
    name: str
    client: str | None
    description: str | None
    status: ProjectStatus
    due_date: date | None
    created_at: datetime
    requests_total: int = 0
    requests_open: int = 0
    progress_pct: int | None = None
    est_total: Decimal | None = None
    est_incomplete: bool = False


class RequestProjectIn(BaseModel):
    project_id: uuid.UUID | None


# ---------------------------------------------------------------- mantenimiento

class MaintenanceTaskIn(BaseModel):
    printer_id: uuid.UUID
    name: str = Field(min_length=2, max_length=120)
    instructions: str | None = Field(default=None, max_length=4000)
    interval_days: int = Field(ge=1, le=3650)


class MaintenanceTaskUpdate(Patch):
    _required = ("name", "interval_days", "is_active")

    name: str | None = Field(default=None, min_length=2, max_length=120)
    instructions: str | None = Field(default=None, max_length=4000)
    interval_days: int | None = Field(default=None, ge=1, le=3650)
    is_active: bool | None = None


class MaintenanceTaskOut(BaseModel):
    id: uuid.UUID
    printer_id: uuid.UUID
    printer_name: str
    name: str
    instructions: str | None
    interval_days: int
    is_active: bool
    last_done_at: datetime | None
    due_at: datetime
    days_left: int
    state: str            # ok | soon | overdue


class MaintenanceLogIn(BaseModel):
    printer_id: uuid.UUID
    task_id: uuid.UUID | None = None
    kind: MaintenanceKind = MaintenanceKind.preventive
    summary: str = Field(min_length=2, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    cost: Annotated[Decimal, Field(ge=0, le=10000000, decimal_places=2)] | None = None
    downtime_hours: Hours | None = None
    done_at: datetime | None = None


class MaintenanceLogOut(BaseModel):
    id: uuid.UUID
    printer_id: uuid.UUID
    printer_name: str
    task_id: uuid.UUID | None
    task_name: str | None
    kind: MaintenanceKind
    done_at: datetime
    summary: str
    notes: str | None
    cost: Decimal | None
    downtime_hours: Decimal | None
    by: str

RequestOut.model_rebuild()
