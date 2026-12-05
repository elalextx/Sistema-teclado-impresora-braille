# Prueba 7: Prioridad de la orden manual sobre el agente (ventana de 10 minutos)

- **Fecha:** 2026-12-05
- **Criterio esperado:** Tras emitir una orden manual desde el panel web, cualquier decisión del agente durante los siguientes 10 minutos debe ser bloqueada, quedar registrada como bloqueada en el panel y no alterar el estado del actuador `n2`.
- **Trazabilidad:**
  1. **Orden manual desde el panel (`04:40:20.983`):** envío autenticado con `API_TOKEN` de la acción `Detener` (`id: eq07-20261205T074020-2776`).
     - `pc_actuador_n2.log`: `[ACTUADOR] estado=detenida (detenida por eq07-20261205T074020-2776)` (eco del bridge filtrado por idempotencia a las `04:40:21.026`).
     - Panel web y `/api/estado`: `Actuador impresora: detenida` y `manual_activo_hasta: 2026-12-05T07:50:20Z`.
  2. **Disparo del agente dentro de la ventana (`04:42:40.973`):** workflow `agente.yml` (Run ID `47495414812`, 19 s) generó `decision.json` (`id: eq07-20261205T0742`, `accion: imprimir`, `expira: 2026-12-05T07:43:54Z`).
  3. **Bloqueo en `agente/publicar_decision.py` (`04:43:12.203`):**
     - `[AGENTE] bloqueada por orden manual hasta 2026-12-05T07:50:20Z`
     - `[MQTT] Decisión registrada en micro/eq07/agente/decision (bloqueada por orden manual hasta 2026-12-05T07:50:20Z)`
     - No se publicó ningún comando en `micro/eq07/actuador/impresora/cmd`.
  4. **Estado final (`04:43:16.332`):** el actuador `n2` permaneció en `detenida` sin sobrescritura, y el panel mostró `IMPRIMIR (bloqueada por orden manual hasta 2026-12-05T07:50:20Z)` con `Rechazados 0`.
- **Archivos adjuntos:**
  - `prueba7_ejecucion.log`, `prueba7_mqtt.log`, `pc_actuador_n2.log`, `rpi_mosquitto.log`, `pc_mosquitto.log`, `rpi_lider.log`, `pc_lider.log`, `rpi_teclado_n1.log`, `artefacto/decision.json`
  - `panel_antes_orden.jpg`, `panel_detenida_manual.png`, `panel_bloqueo_manual.png` *(capturas del panel)*
