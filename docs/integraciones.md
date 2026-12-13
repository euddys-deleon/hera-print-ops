# Integraciones de HERA (API y MCP)

## 1. Herramientas que se conectan a HERA

### Claves de acceso
- Se crean en **Integraciones → Claves de acceso** (rol administración o jefatura de producción).
- Formato `hera_<prefijo>_<secreto>`. Se muestra **una sola vez**; HERA guarda solo su SHA-256.
- Permisos delegables: `dashboard:view`, `printers:view`, `inventory:view`, `inventory:manage`, `audit:view`.
  Nunca: usuarios, emisión de claves, control de impresoras.
- Permisos efectivos = permisos de la clave ∩ rol actual de quien la creó (si esa persona baja de rol o se desactiva, la clave pierde acceso).
- Vigencia de 30, 90, 365 días o sin vencimiento; revocación inmediata.
- Toda acción hecha con una clave queda en la auditoría con `[vía <nombre de la clave>]`.

### API REST
```
curl -H "Authorization: Bearer hera_xxxx_…" https://hera.taller.local/api/spools
```

### Servidor MCP
- Dirección: `<HERA_PUBLIC_URL>/mcp`, transporte Streamable HTTP (sin estado, JSON).
- Autenticación: `Authorization: Bearer hera_…`.
- Herramientas:

| Herramienta | Permiso | Efecto |
| --- | --- | --- |
| `resumen_panel` | dashboard:view | lectura |
| `listar_impresoras` | printers:view | lectura |
| `listar_bobinas` | inventory:view | lectura |
| `consultar_bobina` | inventory:view | lectura |
| `reservar_material` | inventory:manage | crea una reserva (falla si no hay disponible) |
| `liberar_reserva` | inventory:manage | libera una reserva |

Ejemplo de configuración de cliente:
```json
{ "mcpServers": { "hera": { "type": "http", "url": "https://hera.taller.local/mcp",
  "headers": { "Authorization": "Bearer hera_…" } } } }
```
Protección DNS rebinding: solo se aceptan peticiones cuyo Host sea el de `HERA_PUBLIC_URL` o localhost.

## 2. HERA se conecta a otras herramientas

| Tipo | Qué hace HERA |
| --- | --- |
| API REST | Llamadas GET/POST/PUT/PATCH/DELETE a rutas dentro de la URL base |
| Servidor MCP | Se conecta como cliente, lista herramientas y ejecuta las que elija una persona |
| Webhook | Envía eventos firmados |

Seguridad de salida:
- Solo `http/https`; sin credenciales en la URL; secretos cifrados con Fernet y nunca devueltos.
- Bloqueo permanente de loopback, enlace local (incl. 169.254.169.254), multicast y reservadas.
- Red privada solo con `HERA_OUTBOUND_ALLOW_PRIVATE=true`; hacia Internet solo HTTPS.
- Sin redirecciones, 10 s de tiempo máximo, 1 MB de respuesta máxima.
- Cada prueba, llamada o envío queda en el historial de la conexión.
- Riesgo residual: DNS rebinding entre validación y conexión. Para eliminarlo, usar un proxy de salida con lista blanca.

### Webhooks
Eventos: `inventario.movimiento`, `inventario.reserva`, `inventario.stock_bajo`, `impresora.estado` (y `hera.prueba` al probar).

Cabeceras: `X-Hera-Event`, `X-Hera-Delivery`, `X-Hera-Timestamp` y, si hay secreto,
`X-Hera-Signature: sha256=HMAC_SHA256(secreto, timestamp + "." + cuerpo)`.

Verificación en el receptor (Python):
```python
import hashlib, hmac
esperado = "sha256=" + hmac.new(secreto.encode(), ts.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()
assert hmac.compare_digest(esperado, firma)
```
Un webhook caído nunca revierte la operación de inventario; queda registrado como fallido.

## 3. Sincronización de solicitudes con otra herramienta

Para herramientas donde la gente ya registra pedidos (mesa de ayuda, ERP, formulario). Se activa
sobre una conexión **API REST** en Integraciones → «Solicitudes 3D».

- **Lectura periódica:** cada *N* minutos (1–1440) HERA hace `GET <ruta de la lista>` y toma la
  lista de la ruta indicada en la respuesta (`data.items`). Un campo de filtro opcional deja pasar
  solo lo que es impresión 3D. Las nuevas se crean en HERA a nombre de un usuario técnico sin
  acceso («Herramienta: <nombre>»); quién lo pidió en la herramienta se guarda aparte y solo lo ve
  gestión.
- **Traducción de estados:** una tabla de entrada (valor externo → fase de HERA) y otra de salida
  (fase de HERA → valor externo). Fase sin valor de salida = no se envía.
- **Envío:** cada cambio de fase o avance en HERA marca el vínculo como pendiente y se envía al
  momento (`PATCH|PUT|POST <ruta con {id}>` con una plantilla JSON y marcadores `{{status}}`,
  `{{overall_pct}}`, `{{progress}}`, `{{note}}`, `{{hera_code}}`…). Si falla, se reintenta en
  cada ejecución hasta 10 veces y luego queda en error hasta «Reintentar envíos».
- **Quién manda:** HERA. Desde la herramienta solo se acepta la **cancelación** de algo que aún
  espera; cualquier otro cambio de estado se cuenta como conflicto y HERA reenvía el suyo. Título,
  descripción, cantidad, color, material, medidas y fecha se actualizan desde la herramienta solo
  mientras la solicitud está «Recibida» o «En revisión».
- **Orden y concurrencia:** un bloqueo consultivo por vínculo y un contador de cambios
  (`change_seq`) evitan envíos simultáneos y que se pierda un cambio hecho durante un envío.
- **Programador:** `POST /api/sync/run` con `Authorization: Bearer $HERA_SYNC_TOKEN` ejecuta lo que
  toque según el intervalo de cada conexión. En servidor propio: un `cron` o `systemd timer` cada
  minuto. En la nube provisional: `pg_cron` + `pg_net` de Supabase, con el token en Supabase Vault.
- **Límites:** sin paginación (la ruta de la lista debe devolver las solicitudes abiertas, máx.
  500 por lectura y 1 MB); los adjuntos de la herramienta no se copian todavía.

## 4. Pendiente
- Control de impresoras por MCP: no antes de la Fase 3 y solo para capacidades verificadas, con confirmación humana.
- Reintentos automáticos de webhooks con espera creciente.
- OAuth 2.1 para clientes MCP que no admiten cabeceras fijas.
