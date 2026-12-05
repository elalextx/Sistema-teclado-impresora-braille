# Prueba 1: Desconectar USB de un Arduino (Nodo n1)

- **Fecha:** 2026-12-05
- **Criterio esperado:** Detección de caída en menos de 30 s y continuidad del otro nodo (`n2`).
- **Hora de falla (desconexión física `/dev/ttyUSB0`):** `02:35:05.344`
- **Hora de reacción (estado `offline` recibido por MQTT en el PC):** `02:35:05.344`
- **Tiempo transcurrido:** < 1 ms (cumple < 30 s).
- **Resultado observado:**
  - `teclado_braille.py` capturó `SerialException` y el bloque `finally` publicó `{"nodo": "n1", "estado": "offline"}` retenido vía `PuenteMQTT.detener()`.
  - El panel mostró el banner `Sistema degradado: Nodo n1 caído` y `Nodo n1: offline`.
  - `Nodo n2` permaneció `online`, `Actuador impresora` en `libre` y `Líder: rpi` sin rechazos (`Rechazados 0`).
- **Archivos adjuntos:**
  - `prueba1_teclado_n1.log`
  - `prueba1_estados_mqtt.log`
  - `panel_n1_offline.png` *(captura del panel)*
