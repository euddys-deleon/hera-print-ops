# Fase 0 — Pruebas físicas en la red del departamento

- **Estado:** pendiente
- **Última actualización:** 2026-12-11

Ninguna capacidad remota se marca como verificada hasta completar su prueba en la máquina real.

- [ ] Anotar versión de firmware y modo de red (pantalla de la impresora).
- [ ] Registrar la 5M Pro en HERA con IP, serie y check code, y pulsar **Probar conexión** (lectura `/detail`).
- [ ] Repetir la prueba con la impresora imprimiendo: comparar avance, capas y tiempo restante con la pantalla.
- [ ] Abrir `http://<ip>:8080/?action=stream` desde un equipo de la LAN.
- [ ] Comprobar si la API responde en modo nube o solo en modo solo LAN.
- [ ] (Fase 3) Subir un G-code pequeño sin arrancar; arrancarlo con `/printGcode`.
- [ ] (Fase 3) Pausar, reanudar y cancelar un trabajo de prueba.
- [ ] (Fase 3) Subir un archivo de más de 50 MB y medir el tiempo.
- [ ] Comparar el peso estimado de `/detail` con el de OrcaSlicer y con la báscula.
