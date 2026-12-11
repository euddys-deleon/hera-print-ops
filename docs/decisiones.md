# HERA — Decisiones (ADR)

| ADR | Título | Estado | Fecha |
| --- | --- | --- | --- |
| ADR-0001 | Instalación on-premise con gateway local | aprobada | 2026-12-11 |
| ADR-0002 | Stack FastAPI + PostgreSQL + Next.js | implementada | 2026-12-11 |
| ADR-0003 | Inventario como libro de movimientos inmutable | implementada | 2026-12-11 |
| ADR-0004 | Capacidades por impresora con estado verificado | implementada | 2026-12-11 |
| ADR-0005 | OrcaSlicer envía a HERA como host compatible con OctoPrint | propuesta | 2026-12-11 |
| ADR-0006 | Paleta de marca rosa → magenta → morado | implementada | 2026-12-11 |

## ADR-0001 — Instalación on-premise con gateway local
- **Contexto:** la API de Flashforge es HTTP sin cifrar con credencial estática; las impresoras no deben exponerse.
- **Opciones:** 1) nube + túnel a cada impresora; 2) servidor en la LAN + gateway; 3) nube + gateway saliente.
- **Decisión:** 2 ahora, compatible con 3 después (el gateway siempre abre la conexión hacia afuera).
- **Justificación:** sin costo de nube, mínima exposición, latencia baja.
- **Impacto:** requiere un equipo encendido en la red del departamento y copias de seguridad locales.

## ADR-0002 — Stack
- **Decisión:** Python 3.13 / FastAPI / SQLAlchemy 2 / Alembic; PostgreSQL 16; Next.js 16 / React 19 / Tailwind 4.
- **Justificación:** protocolos de máquinas y lectura de G-code/3MF en Python compartidos con el gateway; bloqueos de fila de PostgreSQL para reservas.

## ADR-0003 — Inventario como libro de movimientos
- **Decisión:** el restante de una bobina es la suma de `inventory_movements`; disponible = restante − reservas activas. UPDATE/DELETE prohibidos por trigger. Reservas con `SELECT … FOR UPDATE`.
- **Impacto:** trazabilidad completa; correcciones solo mediante ajustes con motivo o pesaje.

## ADR-0004 — Capacidades verificadas
- **Decisión:** cada capacidad (leer estado, cámara, subir, iniciar, pausar, cancelar…) tiene estado declarada / verificada / fallida / no soportada. La interfaz solo habilita acciones verificadas. Cambiar IP o credenciales devuelve todo a "declarada".

## ADR-0005 — OrcaSlicer → HERA (propuesta)
- **Decisión propuesta:** HERA expone `/api/version` y `/api/files/local` compatibles con OctoPrint; OrcaSlicer envía ahí; HERA registra, lee metadatos y el gateway envía a la máquina tras aprobación.
- **Próximo paso:** prueba con la versión de OrcaSlicer del departamento (Fase 3).

## ADR-0006 — Paleta de marca
- **Contexto:** el responsable entregó un degradado de referencia (rosa #FE43A9 → magenta #C833B9 → morado #390454).
- **Decisión:** fondos morado profundo (#180A24), acento rosa #FF4FB4 para "imprimiendo" y acción principal; degradado completo solo en la pantalla de acceso; estados en verde, ámbar, rojo y azul para no confundirse con el acento.
