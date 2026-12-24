"""Modelo de datos de HERA (Fase 1).

Reglas que el esquema hace cumplir:
- El peso restante de una bobina no es una columna editable: es la suma de sus
  movimientos en `inventory_movements` (libro mayor de inventario).
- Las reservas viven en `material_reservations`; disponible = restante - reservas activas.
- Cada capacidad remota de una impresora tiene un estado (declarada, verificada, fallida,
  no soportada). La interfaz solo habilita acciones verificadas.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, native_enum=False, validate_strings=True, length=32,
                values_callable=lambda x: [m.value for m in x])


class Role(str, enum.Enum):
    admin = "admin"
    production_manager = "production_manager"
    operator = "operator"
    requester = "requester"
    viewer = "viewer"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    department: Mapped[str | None] = mapped_column(String(120))
    # Datos del solicitante (los ve solo administración/producción para decidir prioridades).
    company: Mapped[str | None] = mapped_column(String(160))
    job_title: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship()


class AuditLog(Base):
    """Registro de auditoría de solo inserción."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(String(300))
    data: Mapped[dict | None] = mapped_column(JsonType)
    ip: Mapped[str | None] = mapped_column(String(64))

    user: Mapped[User | None] = relationship()


# ---------------------------------------------------------------- impresoras

class PrinterKind(str, enum.Enum):
    fdm = "fdm"
    laser = "laser"
    resin = "resin"
    other = "other"


class ConnectorType(str, enum.Enum):
    """Adaptador que usará el gateway para hablar con la máquina."""

    flashforge_http = "flashforge_http"   # Adventurer 5M / 5M Pro / AD5X (HTTP 8898)
    moonraker = "moonraker"               # futuro
    manual = "manual"                     # sin control remoto


class OperationalStatus(str, enum.Enum):
    """Estado que decide el responsable (no proviene de la máquina)."""

    active = "active"
    maintenance = "maintenance"
    inactive = "inactive"


class ConnectionStatus(str, enum.Enum):
    unknown = "unknown"          # nunca probada
    online = "online"
    offline = "offline"
    auth_error = "auth_error"
    lan_mode_required = "lan_mode_required"
    error = "error"
    not_applicable = "not_applicable"  # máquinas manuales


class Capability(str, enum.Enum):
    status_read = "status_read"
    camera_stream = "camera_stream"
    file_upload = "file_upload"
    start_print = "start_print"
    pause_resume = "pause_resume"
    cancel = "cancel"
    temperature_read = "temperature_read"
    multi_material = "multi_material"


class CapabilityState(str, enum.Enum):
    declared = "declared"        # según documentación, no probada en esta máquina
    verified = "verified"        # probada en esta máquina
    failed = "failed"            # se probó y falló
    unsupported = "unsupported"  # la máquina no la tiene


class Printer(Base):
    __tablename__ = "printers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    manufacturer: Mapped[str] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(80))
    serial_number: Mapped[str | None] = mapped_column(String(80))
    asset_tag: Mapped[str | None] = mapped_column(String(40))
    kind: Mapped[PrinterKind] = mapped_column(_enum(PrinterKind, "printer_kind"))
    connector: Mapped[ConnectorType] = mapped_column(_enum(ConnectorType, "connector_type"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    port: Mapped[int | None] = mapped_column(Integer)
    protocol: Mapped[str | None] = mapped_column(String(32))
    # Credenciales (p. ej. check code de Flashforge) cifradas con Fernet. Nunca se devuelven.
    credentials_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)

    build_x_mm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    build_y_mm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    build_z_mm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    color_channels: Mapped[int] = mapped_column(Integer, default=1)
    has_camera: Mapped[bool] = mapped_column(Boolean, default=False)
    technologies: Mapped[list] = mapped_column(JsonType, default=list)
    compatible_materials: Mapped[list] = mapped_column(JsonType, default=list)
    specs: Mapped[dict] = mapped_column(JsonType, default=dict)  # láser: potencia, área, etc.
    commissioned_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)

    operational_status: Mapped[OperationalStatus] = mapped_column(
        _enum(OperationalStatus, "operational_status"), default=OperationalStatus.active)
    connection_status: Mapped[ConnectionStatus] = mapped_column(
        _enum(ConnectionStatus, "connection_status"), default=ConnectionStatus.unknown)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Última instantánea normalizada recibida de la máquina (nunca simulada).
    last_snapshot: Mapped[dict | None] = mapped_column(JsonType)
    firmware_version: Mapped[str | None] = mapped_column(String(40))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    capabilities: Mapped[list[PrinterCapability]] = relationship(
        back_populates="printer", cascade="all, delete-orphan", order_by="PrinterCapability.capability")
    channels: Mapped[list[PrinterChannel]] = relationship(
        back_populates="printer", cascade="all, delete-orphan", order_by="PrinterChannel.index")

    __table_args__ = (
        CheckConstraint("color_channels >= 1 AND color_channels <= 16", name="ck_printer_channels"),
        CheckConstraint("port IS NULL OR (port > 0 AND port < 65536)", name="ck_printer_port"),
    )


class PrinterCapability(Base):
    __tablename__ = "printer_capabilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    printer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("printers.id", ondelete="CASCADE"))
    capability: Mapped[Capability] = mapped_column(_enum(Capability, "capability"))
    state: Mapped[CapabilityState] = mapped_column(_enum(CapabilityState, "capability_state"))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[str | None] = mapped_column(String(300))

    printer: Mapped[Printer] = relationship(back_populates="capabilities")

    __table_args__ = (UniqueConstraint("printer_id", "capability", name="uq_printer_capability"),)


class PrinterChannel(Base):
    """Canal de material (multicolor). Una impresora monocolor tiene un canal."""

    __tablename__ = "printer_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    printer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("printers.id", ondelete="CASCADE"))
    index: Mapped[int] = mapped_column(Integer)
    spool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("spools.id", ondelete="SET NULL"))

    printer: Mapped[Printer] = relationship(back_populates="channels")
    spool: Mapped[Spool | None] = relationship()

    __table_args__ = (
        UniqueConstraint("printer_id", "index", name="uq_printer_channel_index"),
        UniqueConstraint("spool_id", name="uq_channel_spool"),  # una bobina en un solo canal
    )


# ---------------------------------------------------------------- materiales

class MaterialType(Base):
    __tablename__ = "material_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(24), unique=True)  # PLA, PETG, ...
    name: Mapped[str] = mapped_column(String(80))
    density_g_cm3: Mapped[Decimal | None] = mapped_column(Numeric(5, 3))
    min_stock_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SpoolStatus(str, enum.Enum):
    sealed = "sealed"
    in_use = "in_use"
    empty = "empty"
    archived = "archived"


class Spool(Base):
    __tablename__ = "spools"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(24), unique=True)  # SPL-000001
    brand: Mapped[str] = mapped_column(String(80))
    material_type_id: Mapped[int] = mapped_column(ForeignKey("material_types.id"))
    color_name: Mapped[str] = mapped_column(String(60))
    color_hex: Mapped[str | None] = mapped_column(String(7))
    initial_net_weight_g: Mapped[Decimal] = mapped_column(Numeric(10, 1))
    empty_spool_weight_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), default="DOP")
    purchased_on: Mapped[date | None] = mapped_column(Date)
    supplier: Mapped[str | None] = mapped_column(String(120))
    location: Mapped[str | None] = mapped_column(String(80))
    low_stock_threshold_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    status: Mapped[SpoolStatus] = mapped_column(_enum(SpoolStatus, "spool_status"), default=SpoolStatus.sealed)
    compatible_printer_ids: Mapped[list] = mapped_column(JsonType, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    material_type: Mapped[MaterialType] = relationship()

    __table_args__ = (
        CheckConstraint("initial_net_weight_g > 0", name="ck_spool_initial_weight"),
        CheckConstraint("purchase_price >= 0", name="ck_spool_price"),
        CheckConstraint("color_hex IS NULL OR color_hex ~ '^#[0-9A-Fa-f]{6}$'", name="ck_spool_color_hex"),
    )


class MovementKind(str, enum.Enum):
    receipt = "receipt"          # entrada de bobina (+)
    consumption = "consumption"  # consumo conciliado (-)
    adjustment = "adjustment"    # ajuste por pesaje o corrección (+/-)
    loss = "loss"                # pérdida (-), p. ej. impresión fallida
    waste = "waste"              # desperdicio (-), purgas, pruebas
    recovery = "recovery"        # filamento recuperado (+)


MOVEMENT_SIGN = {
    MovementKind.receipt: 1,
    MovementKind.consumption: -1,
    MovementKind.loss: -1,
    MovementKind.waste: -1,
    MovementKind.recovery: 1,
    MovementKind.adjustment: 0,  # el signo lo trae la cantidad
}


class InventoryMovement(Base):
    """Libro mayor de inventario. Nunca se actualiza ni se borra una fila."""

    __tablename__ = "inventory_movements"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    spool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spools.id"), index=True)
    kind: Mapped[MovementKind] = mapped_column(_enum(MovementKind, "movement_kind"))
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # con signo
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 6))   # costo por gramo al momento
    reason: Mapped[str | None] = mapped_column(String(300))
    reference_type: Mapped[str | None] = mapped_column(String(32))
    reference_id: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    spool: Mapped[Spool] = relationship()
    user: Mapped[User | None] = relationship()

    __table_args__ = (CheckConstraint("quantity_g <> 0", name="ck_movement_nonzero"),)


class ReservationStatus(str, enum.Enum):
    active = "active"
    released = "released"
    consumed = "consumed"


class MaterialReservation(Base):
    __tablename__ = "material_reservations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    spool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spools.id"), index=True)
    grams: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[ReservationStatus] = mapped_column(
        _enum(ReservationStatus, "reservation_status"), default=ReservationStatus.active)
    reference_type: Mapped[str | None] = mapped_column(String(32))
    reference_id: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    spool: Mapped[Spool] = relationship()

    __table_args__ = (CheckConstraint("grams > 0", name="ck_reservation_positive"),)


# ================================================================ integraciones (API / MCP)

class ApiKey(Base):
    """Clave de acceso para herramientas externas (API REST y servidor MCP).

    Solo se guarda el SHA-256 del secreto; el valor completo se muestra una única vez.
    Sus permisos efectivos son la intersección de `scopes` con los del rol de quien la creó.
    """
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JsonType, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User] = relationship()


class IntegrationKind(str, enum.Enum):
    http_api = "http_api"      # HERA llama a una API REST externa
    mcp_server = "mcp_server"  # HERA se conecta como cliente a un servidor MCP externo
    webhook = "webhook"        # HERA envía eventos firmados a una URL


class IntegrationAuth(str, enum.Enum):
    none = "none"
    bearer = "bearer"
    header = "header"


class Integration(Base):
    """Conexión saliente de HERA hacia otra herramienta."""
    __tablename__ = "integrations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[IntegrationKind] = mapped_column(_enum(IntegrationKind, "integration_kind"))
    base_url: Mapped[str] = mapped_column(String(500))
    auth_type: Mapped[IntegrationAuth] = mapped_column(_enum(IntegrationAuth, "integration_auth"),
                                                       default=IntegrationAuth.none)
    auth_header_name: Mapped[str | None] = mapped_column(String(60))
    # Secreto (token o firma de webhook) cifrado con Fernet. Nunca se devuelve.
    secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    events: Mapped[list] = mapped_column(JsonType, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_detail: Mapped[str | None] = mapped_column(String(300))
    tools_cache: Mapped[list | None] = mapped_column(JsonType)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class IntegrationDelivery(Base):
    """Registro de cada envío o llamada saliente (traza de auditoría técnica)."""
    __tablename__ = "integration_deliveries"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id"), index=True)
    action: Mapped[str] = mapped_column(String(80))       # evento o herramienta/ruta llamada
    ok: Mapped[bool] = mapped_column(Boolean)
    status_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class RequestSyncConfig(Base):
    """Sincronización de solicitudes con una API externa (conexión de tipo API REST).

    HERA consulta la lista de la herramienta cada `interval_minutes`, importa las nuevas y
    devuelve a la herramienta el estado de HERA cuando cambia. HERA manda en las fases de
    producción; desde fuera solo se acepta la cancelación de una solicitud que aún espera.
    """
    __tablename__ = "request_sync_configs"
    __table_args__ = (CheckConstraint("interval_minutes between 1 and 1440", name="ck_sync_interval"),)

    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id", ondelete="CASCADE"),
                                                      primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=5)
    import_new: Mapped[bool] = mapped_column(Boolean, default=True)
    list_path: Mapped[str] = mapped_column(String(300))
    items_path: Mapped[str | None] = mapped_column(String(120))
    fields: Mapped[dict] = mapped_column(JsonType, default=dict)          # campo HERA → ruta en el JSON externo
    filter_field: Mapped[str | None] = mapped_column(String(120))
    filter_values: Mapped[list] = mapped_column(JsonType, default=list)
    status_in: Mapped[dict] = mapped_column(JsonType, default=dict)       # valor externo → estado HERA
    status_out: Mapped[dict] = mapped_column(JsonType, default=dict)      # estado HERA → valor externo
    push_method: Mapped[str] = mapped_column(String(8), default="PATCH")
    push_path: Mapped[str] = mapped_column(String(300))
    push_body: Mapped[dict | list] = mapped_column(JsonType, default=dict)
    requester_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_detail: Mapped[str | None] = mapped_column(String(300))
    last_counts: Mapped[dict | None] = mapped_column(JsonType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    integration: Mapped[Integration] = relationship()


class RequestSyncLink(Base):
    """Vínculo entre una solicitud de HERA y su registro en la herramienta externa."""
    __tablename__ = "request_sync_links"
    __table_args__ = (UniqueConstraint("integration_id", "external_id", name="uq_sync_link_external"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("print_requests.id", ondelete="CASCADE"), unique=True)
    external_id: Mapped[str] = mapped_column(String(200))
    external_status: Mapped[str | None] = mapped_column(String(120))   # último valor visto o enviado
    external_requester: Mapped[str | None] = mapped_column(String(200))
    pushed_status: Mapped[str | None] = mapped_column(String(32))      # estado HERA enviado con éxito
    push_pending: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    push_attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Sube con cada cambio en HERA: un envío solo se da por bueno si nadie cambió nada mientras tanto.
    change_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(String(300))
    last_pulled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    integration: Mapped[Integration] = relationship()


# ---------------------------------------------------------------- solicitudes de impresión

class RequestPriority(str, enum.Enum):
    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


class RequestStatus(str, enum.Enum):
    received = "received"            # enviada, aún sin revisar
    reviewing = "reviewing"          # producción la está evaluando
    approved = "approved"            # aceptada, pendiente de entrar en cola
    queued = "queued"                # en cola de impresión
    printing = "printing"
    post_processing = "post_processing"
    ready = "ready"                  # lista para entregar
    delivered = "delivered"
    rejected = "rejected"
    cancelled = "cancelled"


class RequestProcess(str, enum.Enum):
    print_3d = "print_3d"
    laser = "laser"


class LaserOperation(str, enum.Enum):
    cut = "cut"
    engrave = "engrave"
    both = "both"


class ProjectStatus(str, enum.Enum):
    active = "active"
    closed = "closed"


class Project(Base):
    """Agrupa solicitudes de un mismo encargo o cliente."""

    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160))
    client: Mapped[str | None] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ProjectStatus] = mapped_column(_enum(ProjectStatus, "project_status"), default=ProjectStatus.active)
    due_date: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CostSettings(Base):
    """Tarifas para estimar costos (una sola fila, id=1)."""

    __tablename__ = "cost_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_hour_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)   # desgaste + energía por hora
    laser_hour_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    labor_hour_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    overhead_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


REQUEST_NUMBER_SEQ = Sequence("print_request_number_seq", start=1)


class PrintRequest(Base):
    """Pedido de un solicitante. `internal_priority` e `internal_notes` nunca se envían
    al solicitante: son la decisión privada de producción."""

    __tablename__ = "print_requests"
    __table_args__ = (
        CheckConstraint("quantity between 1 and 10000", name="ck_request_quantity"),
        CheckConstraint("progress_pct between 0 and 100", name="ck_request_progress"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, REQUEST_NUMBER_SEQ, server_default=REQUEST_NUMBER_SEQ.next_value(),
                                        unique=True, index=True)
    requester_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    width_mm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    depth_mm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    height_mm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    color: Mapped[str] = mapped_column(String(80))
    material: Mapped[str | None] = mapped_column(String(40))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    priority: Mapped[RequestPriority] = mapped_column(_enum(RequestPriority, "request_priority"),
                                                      default=RequestPriority.normal)
    needed_by: Mapped[date | None] = mapped_column(Date)
    status: Mapped[RequestStatus] = mapped_column(_enum(RequestStatus, "request_status"),
                                                  default=RequestStatus.received, index=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)  # avance informado al imprimir
    status_note: Mapped[str | None] = mapped_column(String(500))     # visible para el solicitante
    internal_priority: Mapped[int] = mapped_column(Integer, default=0)
    internal_notes: Mapped[str | None] = mapped_column(Text)
    printer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("printers.id"))
    process: Mapped[RequestProcess] = mapped_column(_enum(RequestProcess, "request_process"),
                                                    default=RequestProcess.print_3d, server_default="print_3d")
    laser_operation: Mapped[LaserOperation | None] = mapped_column(_enum(LaserOperation, "laser_operation"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    # Costeo (solo gestión). Lo estimado lo introduce producción; lo real se registra al terminar.
    cost_spool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("spools.id"))
    est_grams: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    est_machine_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    est_labor_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    actual_grams: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    actual_machine_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    actual_labor_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    requester: Mapped[User] = relationship()
    project: Mapped[Project | None] = relationship()
    cost_spool: Mapped[Spool | None] = relationship()
    printer: Mapped[Printer | None] = relationship()
    files: Mapped[list[PrintRequestFile]] = relationship(
        back_populates="request", order_by="PrintRequestFile.created_at", cascade="all, delete-orphan")
    events: Mapped[list[PrintRequestEvent]] = relationship(
        back_populates="request", order_by="PrintRequestEvent.at", cascade="all, delete-orphan")


class PrintRequestFile(Base):
    """Imagen o modelo adjunto. Se guarda en la base para que el despliegue no dependa
    de un disco local (funciones sin servidor) y viaje con las copias de seguridad."""

    __tablename__ = "print_request_files"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("print_requests.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))        # image | model | document
    content_type: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    # Diferido: hasta 4 MB por archivo que las listas y la cola no necesitan leer.
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    request: Mapped[PrintRequest] = relationship(back_populates="files")


class PrintRequestEvent(Base):
    """Historial de fases que ve el solicitante."""

    __tablename__ = "print_request_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("print_requests.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[RequestStatus] = mapped_column(_enum(RequestStatus, "request_status"))
    note: Mapped[str | None] = mapped_column(String(500))
    by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    request: Mapped[PrintRequest] = relationship(back_populates="events")


# ---------------------------------------------------------------- mantenimiento

class MaintenanceKind(str, enum.Enum):
    preventive = "preventive"
    corrective = "corrective"


class MaintenanceTask(Base):
    """Tarea periódica por máquina (p. ej. limpiar boquilla cada 30 días)."""

    __tablename__ = "maintenance_tasks"
    __table_args__ = (CheckConstraint("interval_days between 1 and 3650", name="ck_maint_interval"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    printer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("printers.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    instructions: Mapped[str | None] = mapped_column(Text)
    interval_days: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    printer: Mapped[Printer] = relationship()


class MaintenanceLog(Base):
    """Registro de lo hecho. Si cumple una tarea, reinicia su plazo."""

    __tablename__ = "maintenance_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    printer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("printers.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("maintenance_tasks.id", ondelete="SET NULL"), index=True)
    kind: Mapped[MaintenanceKind] = mapped_column(_enum(MaintenanceKind, "maintenance_kind"))
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    summary: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    downtime_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    printer: Mapped[Printer] = relationship()
    task: Mapped[MaintenanceTask | None] = relationship()
    by_user: Mapped[User] = relationship()
