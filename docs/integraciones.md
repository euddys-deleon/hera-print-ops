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

## 3. Pendiente
- Control de impresoras por MCP: no antes de la Fase 3 y solo para capacidades verificadas, con confirmación humana.
- Reintentos automáticos de webhooks con espera creciente.
- OAuth 2.1 para clientes MCP que no admiten cabeceras fijas.
