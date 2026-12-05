# Prueba 3: Detener Mosquitto en la Raspberry Pi (cola local y orden `seq`)

- **Fecha:** 2026-12-05
- **Criterio esperado:** Ante caída del broker, el puente encola lecturas localmente sin bloquear el teclado y al restablecerse Mosquitto entrega todas las lecturas en orden y sin huecos de `seq` en `/api/lecturas`.
- **Línea base:** `03:30:58.804` — recepción normal de `seq: 1` (`2026-12-05T06:30:58Z`).
- **Hora de falla (detención de Mosquitto en RPi):** `03:31:46.348`.
- **Escritura durante la caída:** 7 pulsaciones físicas registradas entre `06:32:02Z` y `06:32:20Z` (`seq: 2` a `seq: 8`, `pulsaciones_total: 2..8`, `caracteres_linea: 1..7`), persistidas en `puente/cola_mqtt.jsonl` (verificadas a las `03:33:40.289`).
- **Hora de recuperación (reinicio de Mosquitto en RPi):** `03:34:14.436`.
- **Hora de entrega en ráfaga (PC / bridge MQTT):** `03:35:35.077` (`seq: 2`) hasta `03:35:35.090` (`seq: 8`) — vaciado completo en 13 ms, orden FIFO exacto, sin duplicados ni huecos.
- **Limpieza post-vaciado:** `puente/cola_mqtt.jsonl` fue eliminado automáticamente tras confirmar el envío.
- **Verificación en panel y API:** `Últimas lecturas` y `/api/lecturas` registran `seq: 2` a `seq: 8` con `Rechazados 0`, `Backend ok`, `Broker conectado`, `Base ok` y `Líder: rpi`.
- **Archivos adjuntos:**
  - `hitos.log`, `cola_durante_caida.jsonl`, `prueba3_telemetria_mqtt.log`, `api_lecturas_pc.json`, `rpi_mosquitto.log`, `pc_mosquitto.log`, `rpi_lider.log`, `pc_lider.log`, `pc_actuador_n2.log`, `rpi_teclado_n1.log`
  - `panel_antes_recuperacion.png`, `panel_y_lecturas.jpg` *(capturas del panel)*
