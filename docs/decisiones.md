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

## ADR-0007 — Integraciones por API y MCP
- **Contexto:** el responsable pidió que otras herramientas se conecten a HERA y que HERA se conecte a otras, por API o MCP.
- **Decisión:** un único tipo de credencial para entrar (clave `hera_…`, solo se guarda su SHA-256, permisos = alcances de la clave ∩ rol actual de quien la creó). Servidor MCP con el SDK oficial `mcp` 2.3.0 (Streamable HTTP, sin estado, respuestas JSON) montado en `/mcp` del mismo backend. Salida con lista de destinos validada (anti-SSRF), secretos cifrados con Fernet, webhooks firmados HMAC-SHA256 entregados en segundo plano y registrados.
- **Límites deliberados:** una clave no crea usuarios, no emite claves ni controla impresoras. La gestión de integraciones exige sesión de persona con `integrations:manage`.
- **Riesgo conocido:** el SDK MCP v2 es reciente y trae `httpx2`; versión fijada. Los metadatos OAuth que publica el SDK apuntan a HERA, que no emite tokens OAuth: los clientes deben usar la cabecera Bearer con la clave.
- **Estado:** implementado (PR de integraciones).

## ADR-0008 — Fotos reales de los equipos
- **Decisión:** las tarjetas usan fotos recortadas de los modelos que entregó el responsable (Adventurer 5M Pro, Creator 5 Pro, AlgoLaser Alpha MK2) con una capa SVG dentro del área de trabajo. La animación solo corre con estado `printing` informado por la máquina; la pieza crece con el avance real y las capas usan el color de las bobinas asignadas a cada canal. Sin foto, se usa el dibujo vectorial.
- **Nota:** el láser usa conector manual, así que su animación se activará cuando la Fase 5 registre trabajos manuales "en curso" o se verifique su conexión GRBL por red.

## ADR-0009 — Sincronización de solicitudes con herramientas externas
- **Contexto:** el responsable pidió que HERA consulte cada cierto tiempo las solicitudes de impresión 3D de una herramienta conectada por API y que esa herramienta refleje el estado de HERA.
- **Decisión:** conector genérico configurable sobre las conexiones API REST (ruta de lista, campos por ruta con puntos, filtro de 3D, tablas de estados de entrada y salida, plantilla de envío). HERA es la fuente de verdad de las fases; desde fuera solo se acepta cancelar lo que aún espera. Envío inmediato tras cada cambio más reintentos periódicos (patrón de bandeja de salida con `push_pending`).
- **Programación:** endpoint `POST /api/sync/run` protegido por token. En la nube gratuita se dispara con `pg_cron` + `pg_net` de Supabase cada minuto (las tareas programadas de Vercel en el plan gratuito no sirven para intervalos cortos); en el servidor propio, con cron del sistema.
- **Coste:** ~1 440 invocaciones diarias de la API en Vercel (dentro del plan gratuito); sin coste en Supabase.
- **Estado:** implementado; falta conocer la herramienta real para dejarla configurada.

## ADR-0010 — Temas de temporada
- **Contexto:** el responsable pidió una actualización navideña, también en el logotipo e iconos, fácil de quitar y sin perder el tema base.
- **Decisión:** una temporada es una capa: el atributo `data-temporada` en `<html>`, una hoja en `web/app/temporadas/` y una carpeta en `web/public/marca/`. `web/proxy.ts` decide en cada visita con `HERA_SEASON` y sirve el favicon, los iconos y el manifiesto que correspondan desde las mismas direcciones. El tema base no se modifica.
- **Impacto:** añadir otra temporada es añadir una regla de fechas en `web/lib/season.ts`, una hoja y una carpeta de imágenes. El original del dibujo editable está en `docs/marca/hera-logo-navidad.svg` y los iconos que entregó el responsable, en `web/public/marca/original/`.

## ADR-0011 — Límite de intentos y dirección del cliente
- **Contexto:** `X-Forwarded-For` se aceptaba sin comprobar quién la enviaba, así que cambiarla en cada intento anulaba el límite de acceso.
- **Decisión:** la cabecera se ignora salvo que se declare cuántos proxies propios hay (`HERA_TRUSTED_PROXY_HOPS`), y se lee desde el final. Uvicorn arranca con `--no-proxy-headers`, porque si no aplica su propia confianza. Además hay un tope por cuenta (10) que no depende de la dirección.
- **Contrapartida:** quien conozca un correo puede bloquear ese acceso unos minutos con intentos fallidos. Se acepta frente a permitir adivinar contraseñas sin límite.

## ADR-0012 — Política de contenido con scripts en línea
- **Decisión:** las páginas llevan CSP con `script-src 'self' 'unsafe-inline'`. Una política con `nonce` obligaría a generar cada página en el servidor y se perderían las páginas estáticas.
- **Impacto:** limita destinos de red, marcos, formularios y objetos, pero no frena por sí sola un script inyectado en línea. La defensa principal sigue siendo que React escapa el contenido y que no se usa HTML del usuario.
