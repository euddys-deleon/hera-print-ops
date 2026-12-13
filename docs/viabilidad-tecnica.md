# Viabilidad técnica — resumen

- **Estado:** vigente
- **Última actualización:** 2026-12-11
- **Informe completo (Claude Doc):** https://claude.ai/artifact/P3FngiqnxSxauBt6hBmkV3
- **Relacionados:** [decisiones.md](decisiones.md), [pruebas-fisicas.md](pruebas-fisicas.md)

| Integración | Viabilidad | Evidencia | Falta |
| --- | --- | --- | --- |
| Flashforge 5M Pro: estado, progreso, temperaturas | Alta | API comunitaria Parallel-7 + código de OrcaSlicer | Prueba física |
| Flashforge 5M Pro: subir, iniciar, pausar, cancelar | Alta, sin confirmar | Igual | Prueba física; modo solo LAN según firmware |
| Cámara 5M Pro (MJPEG :8080) | Alta | API comunitaria | Prueba física; proxy en gateway |
| Consumo medido por la impresora | No existe | La máquina no pesa filamento | Conciliar con laminado y báscula |
| OrcaSlicer → HERA | Alta | Host tipo OctoPrint de OrcaSlicer | Probar con la versión instalada |
| Metadatos G-code / 3MF laminado | Alta | Código fuente de OrcaSlicer | Muestras reales |
| Multicolor 4 colores | Depende del modelo | AD5X comparte API | Elegir modelo |
| Láser | Indeterminada | — | Modelo; mientras tanto modo manual |
| Plataforma externa de solicitudes | Indeterminada | — | Nombre, URL, documentación, credenciales de prueba |

## Datos técnicos clave (Flashforge 5M / 5M Pro / AD5X)

- HTTP 8898, JSON, autenticación `serialNumber` + `checkCode` (8 caracteres, pantalla de red).
- `/detail` estado y telemetría; `/uploadGcode` (multipart, `printNow`); `/printGcode`; `/control` con `jobCtl_cmd` pause/continue/cancel.
- Firmware 3.1.3–5.1.4: solo responde en modo solo LAN (`code -2`). 5.1.8+: también en modo nube (no verificado).
- HTTP sin cifrar: la impresora nunca se expone; solo el gateway local habla con ella.
- `estimatedTime` = tiempo restante; se congela en pausa.
- Descubrimiento UDP: 48899 difusión / 225.0.0.9:19000.

Fuentes: https://github.com/Parallel-7/flashforge-api-docs (wiki), https://github.com/SoftFever/OrcaSlicer/blob/main/src/slic3r/Utils/Flashforge.cpp, https://github.com/SoftFever/OrcaSlicer/blob/main/src/libslic3r/GCode.cpp
