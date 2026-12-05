# Prueba 6: Condición del agente (ciclo completo Braille → BETO → Agente en nube → Actuador + Drive)

- **Fecha:** 2026-12-05
- **Criterio esperado:** Tras finalizar un texto en el teclado Braille y procesarse con BETO en la nube, el agente en GitHub Actions decide `imprimir`, sincroniza el informe en Google Drive, y al publicarse la decisión vía MQTT el actuador `n2` ejecuta la orden y el panel refleja el resultado.
- **Trazabilidad del ciclo:**
  1. **Captura Braille (`n1`):** `04:22:35.776`–`04:24:40.191` — escritura física de `kasa`, corrección en línea a `casa` vía LanguageTool y guardado local (`texto_braille_20261205_042440.txt`).
  2. **Revisión BETO en nube:** `04:26:16.122` — `[Nube] Revisión con BETO lista`.
  3. **Workflow `agente.yml` (Run ID `47494169280`, 19 s):**
     - Disparo: `04:27:46.921` (`workflow_dispatch`).
     - Fallback a reglas: `[AVISO] LLM no disponible (HTTPError), pasando a modo reglas`.
     - Sincronización con Drive: `[DRIVE] Sincronizado (200)` — informe creado `eq07-20261205T0728.md`.
     - Decisión generada: `id: eq07-20261205T0728`, `accion: imprimir`, `archivo: texto_braille_02a68f9d9195_corregido.txt`, `motivo: texto corregido listo (1 línea(s))`, `expira: 2026-12-05T07:29:02Z`.
  4. **Publicación MQTT y actuación (`n2`):**
     - `04:28:16.694`: `agente/publicar_decision.py` publica en `micro/eq07/actuador/impresora/cmd` y `micro/eq07/agente/decision` (`orden publicada`).
     - `04:28:16.821`: `[ACTUADOR] estado=imprimiendo (eq07-20261205T0728 (texto_braille_02a68f9d9195_corregido.txt))`.
     - `04:28:16.863`: descarte idempotente del eco del bridge (`[RECHAZADO] orden repetida`).
     - `04:28:21.823`: `[ACTUADOR] estado=libre (fin eq07-20261205T0728)`.
- **Verificación en panel y Google Drive:**
  - Panel web: `Backend ok`, `Broker conectado`, `Base ok`, `Líder: rpi`, `Rechazados 0`; tarjeta `Última decisión del agente` actualizada a `2026-12-05T07:28:02Z — IMPRIMIR (orden publicada)`.
  - Google Drive: archivo `eq07-20261205T0728.md` creado a las `04:28`.
- **Archivos adjuntos:**
  - `prueba6_ejecucion.log`, `prueba6_mqtt.log`, `pc_actuador_n2.log`, `rpi_teclado_n1.log`, `rpi_mosquitto.log`, `pc_mosquitto.log`, `rpi_lider.log`, `pc_lider.log`, `artefacto/decision.json`
  - `panel_decision_agente.png`, `drive_informe.png` *(capturas)*
