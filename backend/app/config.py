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
    # Umbral por defecto de alerta de bobina baja (gramos).
    low_stock_threshold_g: float = 100.0

    # Límite de intentos de inicio de sesión por ventana.
    login_max_attempts: int = 5
    login_window_seconds: int = 300

    # Tiempo máximo de las llamadas a impresoras (segundos).
    printer_timeout_s: float = 5.0

    cors_origins: list[str] = []


@lru_cache
def get_settings() -> Settings:
    return Settings()
