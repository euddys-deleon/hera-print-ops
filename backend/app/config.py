"""Configuración de HERA. Todo valor sensible llega por variables de entorno."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HERA_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://hera@localhost:5432/hera"
    # Clave Fernet (base64 de 32 bytes) para cifrar credenciales de impresoras.
    secret_key: str = Field(default="", description="Fernet key; obligatorio en producción")
    environment: str = "development"

    session_hours: int = 12
    cookie_secure: bool = True
    cookie_name: str = "hera_session"
    csrf_cookie_name: str = "hera_csrf"

    # Moneda base de costos.
    currency: str = "DOP"
    # Zona horaria del taller para fechas de entrega e informes.
    timezone: str = "America/Santo_Domingo"
    # Umbral por defecto de alerta de bobina baja (gramos).
    low_stock_threshold_g: float = 100.0

    # Límite de intentos de inicio de sesión por ventana.
    login_max_attempts: int = 5
    login_window_seconds: int = 300
    # Tope por cuenta sin importar desde qué dirección llegan los intentos.
    login_account_max_attempts: int = 10
    # Tope por dirección (prueba de muchas cuentas desde un mismo origen). Solo se aplica
    # si la dirección es fiable: ver trusted_proxy_hops.
    login_ip_max_attempts: int = 30
    # Cuántos proxies propios añaden la IP del cliente a X-Forwarded-For. 0 = no confiar en
    # esa cabecera (cualquiera puede escribirla). Con Caddy o Nginx delante de la web: 1.
    trusted_proxy_hops: int = 0

    # Registro abierto de solicitantes (solo pueden pedir impresiones y ver lo suyo).
    allow_self_registration: bool = True
    # Adjuntos de solicitudes. Vercel limita el cuerpo de cada petición a 4,5 MB.
    request_file_max_bytes: int = 4_000_000
    request_max_files: int = 6

    # Tiempo máximo de las llamadas a impresoras (segundos).
    printer_timeout_s: float = 5.0

    cors_origins: list[str] = []

    # URL pública con la que los clientes llegan a HERA (p. ej. https://hera.taller.local).
    # Se usa para anunciar el endpoint MCP y validar la cabecera Host contra DNS rebinding.
    public_url: str = "http://localhost:8000"
    # Hosts adicionales aceptados por /mcp (p. ej. el dominio interno de la API detrás de un proxy).
    extra_allowed_hosts: list[str] = []

    # Pooler de conexiones externo (PgBouncer/Supavisor en modo transacción): sin pool local
    # y sin sentencias preparadas. Útil en funciones serverless.
    database_pooled: bool = False

    # Conexiones salientes (API / MCP / webhooks). Por defecto solo HTTPS hacia Internet.
    # Activar para permitir herramientas de la red local (p. ej. n8n en 192.168.x.x).
    outbound_allow_private: bool = False
    outbound_timeout_s: float = 10.0
    outbound_max_response_bytes: int = 1_000_000

    # Sincronización periódica de solicitudes con herramientas externas.
    # El programador (cron del servidor o pg_cron en la nube) llama a POST /api/sync/run
    # con «Authorization: Bearer <sync_token>». Sin token, ese punto de entrada queda cerrado.
    sync_token: str = ""
    sync_max_items: int = 500           # registros externos procesados por ejecución
    sync_max_push_attempts: int = 10    # tras esto, el envío queda en error hasta reintentar a mano


@lru_cache
def get_settings() -> Settings:
    return Settings()
