# Auditoría y actualización integral de HERA

- **Organización:** SIRYNIX
- **Fecha:** 2026-12-24
- **Alcance:** repositorio `hera-print-ops` completo (web, API, base de datos, despliegue)
- **Relacionados:** [README](README.md), [decisiones](docs/decisiones.md) (ADR-0010 a 0012), [despliegue](docs/despliegue.md)

## 1. Resumen ejecutivo

HERA partía de una base sana: roles en el servidor, inventario por libro de movimientos, secretos cifrados y 99 pruebas en verde. La auditoría encontró aun así fallos reales. El más serio permitía probar contraseñas sin límite cambiando una cabecera. También había datos internos visibles para quien no debía, reglas de negocio incompletas y una navegación móvil difícil de usar.

Se corrigió todo lo que no exigía una decisión del responsable, se rediseñaron la navegación, el panel y el acceso, y se añadió un sistema de temporadas con el tema de Navidad, incluidos logotipo, favicon e iconos de instalación. **No hay migraciones de base de datos y no se eliminó ningún dato.**

Dos avisos:

- **La versión en la nube no funciona hoy.** Su base de datos en Supabase está pausada y `/api/health/db` responde 503. No la reactivé sin autorización.
- Todo se probó en un entorno local con datos de ejemplo. Ni la nube, ni el servidor propio, ni las máquinas físicas entraron en las pruebas.

## 2. Arquitectura y tecnologías

| Pieza | Tecnología |
| --- | --- |
| Web | Next.js 16.5.1, React 19, TypeScript, Tailwind 4 |
| API | FastAPI, SQLAlchemy 2, Alembic, Python 3.13; servidor MCP en `/mcp` |
| Datos | PostgreSQL 16; auditoría e inventario de solo inserción, protegidos por disparadores |
| Despliegue | Docker Compose (servidor propio) o Vercel + Supabase (nube provisional) |
| Integración continua | ruff, pytest, pip-audit, npm audit, tsc, eslint, build |

El navegador solo habla con la web, que reenvía `/api` y `/mcp` a la API. Los cinco roles (administración, responsable de producción, operación, solicitante, solo lectura) se comprueban en el servidor.

## 3. Estado inicial

- 99 pruebas de la API en verde, sin dependencias con vulnerabilidades conocidas y compilación correcta.
- Recorrido con los cinco roles en escritorio y móvil: las funciones principales operaban.
- El panel hablaba de una «fase 2» para una cola de producción que ya existía.
- En móvil, doce enlaces en una fila con desplazamiento horizontal; cerrar sesión quedaba fuera de la vista y no se podía cambiar la contraseña.

## 4. Problemas encontrados y plan

P0 crítico, P1 alto, P2 medio, P3 bajo.

| Área | Problema | Impacto | Solución | Prioridad |
| --- | --- | --- | --- | --- |
| Seguridad | Límite de acceso evitable con `X-Forwarded-For` | Adivinar contraseñas sin freno | Corregir | P0, hecho |
| Seguridad | El panel mostraba la auditoría a roles sin ese permiso | Fuga de información interna | Corregir | P1, hecho |
| Seguridad | Una conexión saliente podía enviar su secreto a otro servidor | Robo de credenciales de integraciones | Corregir | P1, hecho |
| Lógica | Cambios de fase simultáneos sobre una misma solicitud | Estados e historial incoherentes | Bloqueo de fila | P1, hecho |
| Rendimiento | Cada consulta de la lista leía los adjuntos completos | Hasta 24 MB por solicitud en cada refresco | Corregir | P1, hecho |
| Navegación | Menú móvil desbordado, sin salir ni contraseña | HERA difícil de usar en el teléfono | Rediseñar | P1, hecho |
| Sesión | Al caducar, la pantalla quedaba con errores | La persona no sabe qué pasa | Llevar a Acceso con aviso | P1, hecho |
| Panel | Texto de «fase 2» en lugar de la cola | Pantalla principal sin lo más útil | Rediseñar | P1, hecho |
| Inventario | Las reservas no se podían consumir desde la web | Reservas abiertas para siempre | Añadir formulario | P1, hecho |
| Datos | Nulos, textos en blanco y fechas pasadas | Errores 500 y solicitudes inválidas | Validar | P2, hecho |
| Costos | El costo solo encontraba el material por nombre | Costos incompletos sin motivo claro | Aceptar código o nombre | P2, hecho |
| Fechas | «Vencido» y «a tiempo» se calculaban en UTC | Fallan de noche en Santo Domingo | Zona horaria configurable | P2, hecho |
| Interfaz | Un fallo de red borraba la pantalla | Pérdida de contexto | Conservar datos y avisar | P2, hecho |
| Interfaz | Diálogos del navegador, mezcla de tú y usted | Aspecto poco cuidado | Unificar | P3, hecho |
| Menú | «Láser» repetía la cola | Dos entradas para lo mismo | Fusionar | P3, hecho |
| Auditoría | No hay pantalla para consultarla completa | Solo accesible por API | Función nueva | P2, pendiente |
| Costos | Los gramos reales se escriben también en inventario | Doble captura | Requiere decisión | P2, pendiente |

**Se mantiene** el modelo de datos, los roles, el libro de movimientos, el flujo de fases, el MCP y la sincronización: están bien planteados.

## 5. Funcionalidades redundantes

- La entrada «Láser» del menú y la pestaña Láser de la cola mostraban lo mismo.
- El panel devolvía `jobs` y `production_cost`, dos campos sin contenido real.
- Los gramos reales de un trabajo se capturan en Costos y también como consumo de inventario (pendiente de decisión, sección 16).

## 6. Funcionalidades eliminadas, fusionadas o simplificadas

- **Fusionada:** «Láser» es ahora una pestaña de la cola (`/cola?proceso=laser`).
- **Eliminado:** los dos campos vacíos del panel y el texto de «fase 2». Una herramienta externa que leyera esos campos dejará de recibirlos; no contenían datos.
- **Simplificado:** el menú pasa de una lista de doce enlaces a tres grupos: Trabajos, Taller y Gestión.
- Ningún módulo, tabla, columna o dato fue eliminado.

## 7. Cambios de interfaz y experiencia

- Menú agrupado en escritorio; cabecera, barra inferior y menú completo en móvil, con contraseña y cierre de sesión.
- Panel con la cola real, trabajos en marcha con su avance, atrasos y actividad agrupada.
- Una sección sin permiso explica el motivo en lugar de mostrar errores.
- Confirmaciones propias que dicen qué va a pasar y si se puede deshacer.
- Estados de carga, vacío, error y datos sin actualizar en toda la aplicación.
- Mensajes de validación en español y trato de usted en toda la interfaz.
- Usuarios se lee como fichas en el teléfono, sin desplazamiento lateral.
- Accesibilidad: enlace para saltar al contenido, campos con etiqueta, zonas táctiles mayores, gráficos utilizables con teclado y respeto a «reducir movimiento».

## 8. Hallazgos de seguridad

Revisión de código guiada por OWASP Top 10, con pruebas en local. **No equivale a una prueba de penetración ni permite afirmar que HERA es segura en producción.**

### S-01 — Límite de intentos evitable (Alta, corregida)
- **Descripción:** la API creía la dirección declarada en `X-Forwarded-For`.
- **Ubicación:** `backend/app/deps.py`, `backend/app/routers/auth.py`, `backend/Dockerfile`.
- **Impacto:** intentos de contraseña ilimitados.
- **Explotación:** enviar una cabecera distinta en cada intento. Comprobado antes del cambio: 8 de 8 intentos admitidos.
- **Solución recomendada:** confiar solo en proxies declarados y limitar por cuenta.
- **Corrección:** `HERA_TRUSTED_PROXY_HOPS`, tope por cuenta y Uvicorn sin su propia confianza en cabeceras.
- **Verificación:** pruebas automáticas y ataque repetido a través de la web: cinco respuestas 401 y después 429. En la primera repetición aún se admitían 10 intentos porque Uvicorn confiaba en conexiones locales; se corrigió y se repitió.

### S-02 — Auditoría visible en el panel (Media, corregida)
- **Descripción:** «Actividad reciente» mostraba toda la auditoría.
- **Ubicación:** `backend/app/routers/dashboard.py`.
- **Impacto:** usuarios, accesos y costos internos a la vista.
- **Explotación:** entrar como solo lectura o usar una clave de API con permiso de panel.
- **Solución recomendada y corrección:** filtrar por permiso de cada rol.
- **Verificación:** prueba automática y consulta con el rol de solo lectura.

### S-03 — Destino de conexiones salientes mal comprobado (Media, corregida)
- **Descripción:** se comparaba el inicio del texto de la dirección, así que `https://a.com.evil.com` pasaba por `https://a.com`.
- **Ubicación:** `backend/app/services/outbound.py`.
- **Impacto:** envío del secreto a un servidor ajeno.
- **Explotación:** requiere influir en la ruta de una conexión.
- **Solución recomendada y corrección:** comparar origen exacto y carpeta.
- **Verificación:** pruebas automáticas con dominios parecidos y rutas `..`.

### S-04 — Cambiar el servidor de una conexión conservaba su secreto (Media, corregida)
- **Descripción:** al editar la dirección, el secreto guardado se enviaba al servidor nuevo.
- **Ubicación:** `backend/app/routers/integrations.py`.
- **Impacto:** extraer un secreto que la interfaz no muestra.
- **Explotación:** requiere permiso de gestionar integraciones.
- **Solución recomendada y corrección:** pedir de nuevo el secreto al cambiar de servidor.
- **Verificación:** prueba automática.

### S-05 — Sin política de contenido ni HSTS (Baja, corregida)
- **Descripción:** faltaban las cabeceras CSP y HSTS.
- **Ubicación:** `web/next.config.ts`.
- **Impacto:** menos contención ante una inyección.
- **Explotación:** requiere otra vulnerabilidad previa.
- **Solución recomendada y corrección:** ambas cabeceras. La CSP conserva `'unsafe-inline'` en scripts (ADR-0012).
- **Verificación:** cabeceras comprobadas en respuestas reales y recorrido sin bloqueos en consola.

### S-06 — Errores 500 con datos fuera de rango (Baja, corregida)
- **Descripción:** nulos y números enormes llegaban a la base de datos.
- **Ubicación:** `backend/app/schemas.py`, `backend/app/main.py`.
- **Impacto:** errores internos y registros ruidosos.
- **Explotación:** cualquier usuario con permiso de escritura.
- **Solución recomendada y corrección:** validar límites y campos obligatorios.
- **Verificación:** nulos, `1e12` y `NaN` responden 422.

### S-07 — Dirección de impresora sin restringir (Baja, corregida)
- **Descripción:** se aceptaban direcciones locales del servidor o públicas.
- **Ubicación:** `backend/app/schemas.py`.
- **Impacto:** usar HERA para alcanzar servicios internos.
- **Explotación:** requiere permiso de gestionar impresoras.
- **Solución recomendada y corrección:** aceptar solo direcciones de red privada.
- **Verificación:** prueba automática.

### S-08 — Fallos silenciosos al revocar claves (Baja, corregida)
- **Descripción:** si revocar una clave fallaba, la pantalla no lo decía.
- **Ubicación:** `web/app/(ops)/integraciones/page.tsx`.
- **Impacto:** creer cerrada una clave que sigue activa.
- **Explotación:** no aplica; es un fallo de aviso.
- **Solución recomendada y corrección:** mostrar el error.
- **Verificación:** revisión de código. **No se simuló el fallo.**

### Riesgos conocidos, sin corregir (Informativa o Baja)

| Riesgo | Por qué sigue | Recomendación |
| --- | --- | --- |
| El registro dice si un correo ya existe | Sin correo saliente no hay alternativa clara | Verificación por correo |
| Bloquear un acceso ajeno con intentos fallidos | Contrapartida del tope por cuenta | Segundo factor |
| La validación de destinos puede eludirse cambiando el DNS entre comprobación y uso | Requiere fijar la dirección en la conexión | Limitar la salida en el cortafuegos |
| Cambiar la dirección de una impresora conserva sus credenciales | Solo lo hacen roles de gestión | Pedir de nuevo el código |
| `/api/health/db` es público | Lo usan las comprobaciones de despliegue | Limitarlo en el proxy |
| Servidor propio por HTTP | Depende de la red del responsable | HTTPS: sin él, contraseñas y sesión viajan sin cifrar |

## 9. Mejoras de rendimiento

- Los adjuntos se leen solo al abrirlos, no en cada refresco de la lista.
- Menos consultas en cola, proyectos, costos e informes: se eliminó la repetición por fila.
- Las solicitudes cerradas se limitan a las 200 más recientes.
- La web deja de consultar mientras la pestaña está oculta.
- Logotipo de 92 KB a 40 KB (WebP). Solo se descarga la versión en uso.

No se midieron tiempos en producción, así que no se dan porcentajes.

## 10. Cambios implementados

API: `clock.py` (zona horaria), validación común de ediciones, bloqueo de fila en cambios de fase, panel con la cola real y promedios de costo compartidos. Operación puede cancelar y añadir archivos en sus propias solicitudes.

Web: componentes compartidos `Shell`, `Brand`, `Season`, `Confirm`, `Icons`; utilidades `poll`, `season` y formato de fechas.

Despliegue: variables nuevas y opcionales `HERA_SEASON`, `HERA_TRUSTED_PROXY_HOPS`, `HERA_TIMEZONE`. No se añadió ninguna dependencia.

## 11. Diseño navideño

La idea es que la Navidad la fabrique el propio taller: en el acceso, un árbol se imprime capa por capa y se le encienden las luces.

| Lugar | Versión navideña |
| --- | --- |
| Logotipo, acceso y menú | Gorro en la pluma, nieve sobre la impresora y bayas doradas; la forma original se reconoce |
| Pantalla de carga | El mismo símbolo sobre capas que se depositan |
| Favicon, iconos de móvil y manifiesto de instalación | Variante propia |
| Interior | Guirnalda de luces en la cabecera, acento cálido y saludo según el día |
| Estados vacíos y avisos | Regalo dibujado en línea y marca estacional |
| Acceso | Nieve ligera, detenida si la persona pidió reducir movimiento |

**Cómo se activa y se quita**

- Con `HERA_SEASON=auto`, empieza el 1 de diciembre y termina sola tras el 6 de enero.
- `HERA_SEASON=off` devuelve el tema base al reiniciar la web, sin tocar código.
- Cada persona puede apagar los adornos con un interruptor, solo en su navegador.

El tema base está intacto y los iconos originales se conservan en `web/public/marca/original/`. El dibujo navideño editable está en `docs/marca/hera-logo-navidad.svg`.

## 12. Archivos modificados

- **API:** `backend/app/` (`clock`, `config`, `deps`, `main`, `mcp_server`, `models`, `schemas`, `security`), `routers/` (`auth`, `dashboard`, `integrations`, `projects`, `reports`, `requests`), `services/` (`costs`, `outbound`), `backend/Dockerfile`.
- **Pruebas:** `backend/tests/test_auditoria.py` (nuevo), `conftest`, `test_auth`, `test_dashboard`, `test_requests`.
- **Web:** todas las pantallas de `web/app/(ops)`, `web/app/acceso`, `web/app/layout.tsx`, `globals.css`, `temporadas/navidad.css`, `web/components/`, `web/lib/`, `web/proxy.ts`, `web/next.config.ts`.
- **Imágenes:** `web/public/marca/` (base, `navidad/`, `original/`) y `docs/marca/`.
- **Documentación y despliegue:** `README.md`, `docs/decisiones.md`, `docs/despliegue.md`, `.env.example`, `docker-compose.yml`.

## 13. Migraciones realizadas

Ninguna. La versión anterior puede volver a desplegarse sin tocar la base de datos.

## 14. Pruebas ejecutadas

| Prueba | Resultado |
| --- | --- |
| API, PostgreSQL real | 126 de 126 (eran 99) |
| ruff, con las reglas de la integración continua | Sin avisos |
| tsc, eslint y compilación de la web | Correctos |
| pip-audit y npm audit, antes de los cambios | Sin vulnerabilidades conocidas; no hay dependencias nuevas |
| Recorrido de 4 roles, escritorio y móvil | Sin errores de consola |
| Solicitud completa: crear con archivo, aprobar, poner en cola, imprimir, acabar, entregar | Correcto |
| Cancelación por operación, consumo de reserva, descarga de CSV, cola láser | Correcto |
| Permisos: el solicitante no ve costos ni notas internas ni entra en Usuarios | Correcto |
| Sesión perdida y contraseña equivocada | Correcto |
| Pantalla de 360 px en cinco secciones | Sin desborde |
| Tema: `auto`, `off`, interruptor personal, favicon y manifiesto | Correcto |
| Registros de API y web durante las pruebas | Sin errores |

El rol de responsable de producción se recorrió antes de los cambios, no después; sus permisos sí están en las pruebas de la API.

## 15. Errores corregidos durante el trabajo

- La nueva comprobación de destinos bloqueaba identificadores con `/` en la sincronización.
- Los primeros topes de registro y recuperación habrían cerrado el paso a toda una oficina detrás de una misma dirección.
- La confianza propia de Uvicorn en `X-Forwarded-For` (S-01).
- La tabla de Usuarios ensanchaba la página en el teléfono.

## 16. Problemas pendientes

1. **Reactivar la base de datos de la nube.** Requiere autorización.
2. **Decidir si los gramos reales de un trabajo descuentan inventario automáticamente.** Afecta a costos y existencias, por eso no se cambió.
3. Pantalla para consultar la auditoría.
4. HTTPS en el servidor propio.
5. Averiguar cuántos proxies hay en la nube antes de subir `HERA_TRUSTED_PROXY_HOPS`; mientras tanto actúa el tope por cuenta.

## 17. Limitaciones

- La nube no se pudo auditar en funcionamiento porque su base está pausada.
- El servidor propio no es alcanzable desde el entorno de trabajo.
- No se probó con impresoras ni láser reales, ni con la herramienta externa de solicitudes.
- No se construyeron las imágenes de Docker en este trabajo.
- No hubo prueba de penetración, de carga ni con lector de pantalla.
- Solo se probó en Chromium; Safari y Firefox no.
- Un icono ya instalado en un teléfono puede tardar en cambiar: lo decide el sistema operativo.

## 18. Recomendaciones futuras

1. Segundo factor para administración y producción.
2. Copias de seguridad automáticas y un ensayo de restauración.
3. Pruebas de navegador en la integración continua, a partir del recorrido usado aquí.
4. Avisos por correo cuando una solicitud cambie de fase.
5. Verificar las máquinas con la guía `docs/pruebas-fisicas.md`.

## Comparación antes y después

| Aspecto | Antes | Después |
| --- | --- | --- |
| Intentos de contraseña cambiando la cabecera | Sin límite | Bloqueo tras 5 |
| Pruebas de la API | 99 | 126 |
| Panel | Texto de «fase 2» | Cola real, trabajos en marcha y atrasos |
| Menú en móvil | 12 enlaces en fila | Barra inferior y menú agrupado |
| Salir y cambiar contraseña en móvil | Oculto o imposible | En el menú |
| Sesión caducada | Pantalla con errores | Vuelta a Acceso con aviso |
| Reservas | Solo se podían liberar | También consumir con gramos reales |
| Adjuntos en la lista | Leídos en cada refresco | Solo al abrirlos |
| Confirmaciones | Diálogo del navegador | Diálogo propio con consecuencias |
| Marca | Un logotipo PNG | Base y Navidad, intercambiables sin tocar código |

**Volver atrás:** el punto de partida es el commit `054f586`. Basta con revertir la fusión.

---
SIRYNIX · soporte@sirynix.com
