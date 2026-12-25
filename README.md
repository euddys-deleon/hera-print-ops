# HERA — Operaciones de impresión 3D

Centro de operaciones del departamento de impresión 3D de **SIRYNIX**: impresoras, inventario de filamento por bobina y en gramos, reservas, solicitudes, cola de producción, costos, mantenimiento, proyectos e informes. En fases siguientes: integración con OrcaSlicer, gateway local y envío de trabajos a las máquinas.

- **Estado:** en uso; auditoría integral de diciembre de 2026 en [AUDITORIA_Y_ACTUALIZACION_INTEGRAL.md](AUDITORIA_Y_ACTUALIZACION_INTEGRAL.md)
- **Última actualización:** 2026-12-24
- **Informe de viabilidad y arquitectura:** [docs/viabilidad-tecnica.md](docs/viabilidad-tecnica.md)
- **Decisiones (ADR):** [docs/decisiones.md](docs/decisiones.md)

## Qué incluye

| Módulo | Estado |
| --- | --- |
| Autenticación por sesión (cookie HttpOnly + CSRF, o token Bearer), 5 roles, límite de intentos | Hecho y probado |
| Auditoría de solo inserción (bloqueada a nivel de base de datos) | Hecho y probado |
| Impresoras: alta, edición, desactivación, canales de color, perfiles y capacidades con estado | Hecho y probado |
| Prueba de conexión Flashforge (`/detail`, solo lectura) con credenciales cifradas | Probado contra respuestas simuladas; **sin probar en hardware** |
| Inventario por bobina: libro de movimientos inmutable, costo por gramo, pesaje, alertas | Hecho y probado |
| Reservas con bloqueo de fila (sin doble reserva) y consumo conciliado | Hecho y probado |
| Lector de metadatos de OrcaSlicer (G-code y 3MF laminado) | Biblioteca probada; se conecta en Fase 3 |
| Solicitudes, cola (3D y láser), proyectos, costos, mantenimiento e informes | Hecho y probado |
| Sincronización de solicitudes con una herramienta externa | Hecho; falta configurarla con la herramienta real |
| Temas de temporada (Navidad) con logotipo e iconos propios | Hecho y probado; ver [docs/despliegue.md](docs/despliegue.md) |

No existe todavía: envío de trabajos a las máquinas, gateway local, lectura automática de horas y gramos de las impresoras ni pantalla para consultar la auditoría completa.

## Integraciones (API y MCP)

Detalle en [docs/integraciones.md](docs/integraciones.md).

- **Entrada:** claves `hera_…` con permisos delegados (lectura de panel, impresoras, inventario, auditoría; reservas e inventario si se marca). Sirven para la API REST (`Authorization: Bearer`) y para el servidor MCP en `/mcp` (Streamable HTTP). Herramientas MCP: `resumen_panel`, `listar_impresoras`, `listar_bobinas`, `consultar_bobina`, `reservar_material`, `liberar_reserva`. No hay control de impresoras por clave.
- **Salida:** conexiones a APIs REST, a servidores MCP externos (HERA actúa como cliente) y webhooks firmados con HMAC para los eventos `inventario.movimiento`, `inventario.reserva`, `inventario.stock_bajo` e `impresora.estado`.

## Estructura

```
backend/   API FastAPI + SQLAlchemy + Alembic (Python 3.13)
  app/adapters/flashforge.py        API local Flashforge (5M / 5M Pro / AD5X)
  app/adapters/slicer_metadata.py   tiempo y gramos por filamento desde OrcaSlicer
  app/services/inventory.py         libro de movimientos y reservas
  migrations/                       esquema versionado
  tests/                            pruebas contra PostgreSQL real
web/       Next.js 16 + React 19 + Tailwind 4 (tema oscuro propio)
docs/      viabilidad, decisiones, pruebas físicas
```

## Ejecutar en desarrollo

Requisitos: Python 3.13, Node 22, PostgreSQL 16.

```bash
# API
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export HERA_DATABASE_URL="postgresql+psycopg://hera@localhost:5432/hera"
export HERA_SECRET_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export HERA_COOKIE_SECURE=false        # solo en desarrollo sin HTTPS
alembic upgrade head
python -m app.cli seed-materials
python -m app.cli create-admin --email responsable@sirynix.com --name "Responsable"
uvicorn app.main:app --no-proxy-headers --port 8000

# Web (otra terminal)
cd web && npm install && npm run dev   # http://localhost:3000, /api se reenvía a :8000
```

## Instalación on-premise (Docker)

```bash
cp .env.example .env        # completar POSTGRES_PASSWORD, HERA_SECRET_KEY, HERA_PUBLIC_URL (y HERA_SYNC_TOKEN si se sincroniza)
docker compose up -d --build
docker compose exec api python -m app.cli seed-materials
docker compose exec api python -m app.cli create-admin --email ... --name "..."
```

Servir la web detrás de HTTPS (proxy inverso de la red interna). La clave `HERA_SECRET_KEY` se guarda en el gestor de contraseñas: sin ella no se pueden descifrar los check codes.

## Pruebas

```bash
cd backend && pytest -q        # requiere PostgreSQL; usa la base indicada en HERA_DATABASE_URL (se borra)
cd web && npx tsc --noEmit && npm run lint && npm run build
```

## Variables de entorno

| Variable | Uso |
| --- | --- |
| `HERA_DATABASE_URL` | Conexión a PostgreSQL |
| `HERA_SECRET_KEY` | Clave Fernet para cifrar credenciales de impresoras (obligatoria) |
| `HERA_COOKIE_SECURE` | `true` con HTTPS |
| `HERA_ENVIRONMENT` | `production` oculta la documentación interactiva de la API |
| `HERA_PUBLIC_URL` | URL con la que se accede a HERA; anuncia `/mcp` y valida la cabecera Host |
| `HERA_OUTBOUND_ALLOW_PRIVATE` | `true` permite conexiones salientes a la red local (por defecto solo HTTPS a Internet) |
| `HERA_SYNC_TOKEN` | Token del programador que llama a `POST /api/sync/run` (sincronización de solicitudes); vacío = desactivado |
| `HERA_TRUSTED_PROXY_HOPS` | Proxies propios que añaden `X-Forwarded-For`; `0` = no confiar en la cabecera |
| `HERA_TIMEZONE` | Zona horaria de plazos e informes (`America/Santo_Domingo`) |
| `HERA_SEASON` (web) | Tema de temporada: `auto`, `off` o `navidad` |
| `HERA_API_URL` (web) | URL interna de la API para el reenvío de `/api` y `/mcp` |

## Usuarios

Pantalla **Usuarios** (solo administración): alta, edición de nombre, rol y departamento, desactivación y reactivación, restablecer contraseña y cerrar sesiones. Un cambio de rol, una desactivación o un restablecimiento cierran las sesiones abiertas de esa persona. No se puede cambiar el propio rol ni desactivarse, y siempre queda al menos un administrador activo. Cada persona puede cambiar su contraseña desde **Mi contraseña**. El límite de intentos de acceso se guarda en la base de datos, así funciona igual con varias instancias.

## Despliegue

Guía completa, paso a paso, en [docs/despliegue.md](docs/despliegue.md): servidor propio con Docker Compose (destino final, el único que alcanza las impresoras de la LAN) y nube gratuita con Vercel + Supabase (versión provisional publicada en https://hera-print-ops.vercel.app).

## Roles

| Rol | Puede |
| --- | --- |
| Administrador | Todo, incluidos usuarios |
| Responsable de producción | Todo salvo usuarios |
| Operador | Ver, probar conexión, controlar impresoras (Fase 3), mover inventario y reservas |
| Solicitante | Pedir trabajos y seguir los propios. No ve panel, impresoras ni inventario |
| Solo lectura | Ver impresoras, inventario y panel |

---
SIRYNIX · soporte@sirynix.com
