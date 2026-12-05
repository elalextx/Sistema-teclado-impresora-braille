# Prueba 5: Seguridad ACL MQTT, orden vencida y descarte de duplicados

- **Fecha:** 2026-12-05
- **Criterios esperados:**
  1. El broker rechaza por ACL un `PUBLISH` del usuario `agente` sobre telemetría (`micro/eq07/nodo/n1/telemetria`) y ningún suscriptor (`backend`) lo recibe.
  2. El actuador `n2` descarta una orden con `expira` en el pasado sin alterar su estado.
  3. El actuador `n2` descarta una orden repetida con el mismo `id` vigente (idempotencia).
- **Resultados observados:**
  - **5A — ACL denegada (`04:14:58.977`):**
    - `mosquitto_pub -u agente -t micro/eq07/nodo/n1/telemetria -q 1 -d` fue descartado silenciosamente en MQTT 3.1.1.
    - `pc_mosquitto.log` registró: `Denied PUBLISH from auto-DD556C1E-7FEE-F7D7-5372-6EFF5A627F90 (d0, q1, r0, m1, 'micro/eq07/nodo/n1/telemetria', ... (89 bytes))` y `Sending PUBACK ... (m1, rc135)`.
    - `prueba5_sub_backend.log` confirmó que el usuario `backend` no recibió ningún mensaje en `micro/eq07/nodo/n1/telemetria`.
  - **5B — Orden vencida (`04:15:00.996`):**
    - Publicación autorizada en `micro/eq07/actuador/impresora/cmd` con `id: "ord-vencida-05"` y `expira: "2020-01-01T00:00:00Z"`.
    - `pc_actuador_n2.log` (`04:15:01.011`): `[RECHAZADO] orden vencida (ord-vencida-05, expira=2020-01-01T00:00:00Z)`.
    - Estado del actuador sin cambios (`libre`), confirmado en `prueba5_sub_backend.log`.
  - **5C — Orden vigente y duplicada (`04:15:03.012` y `04:15:05.021`):**
    - Primera entrega vigente (`id: "ord-dup-05"`, `expira: "2026-12-05T07:20:03Z"`) aceptada a las `04:15:03.019` -> `[ACTUADOR] estado=imprimiendo (ord-dup-05 (prueba_dup.txt))`.
    - Segunda entrega del mismo `id` a las `04:15:05.021` descartada a las `04:15:05.031` -> `[RECHAZADO] orden repetida (ord-dup-05)`. *(También filtró automáticamente el eco del bridge a las `04:15:03.061`).*
    - Cierre normal a las `04:15:08.021` -> `[ACTUADOR] estado=libre (fin ord-dup-05)`.
- **Archivos adjuntos:**
  - `prueba5_ejecucion.log`, `pc_mosquitto.log`, `rpi_mosquitto.log`, `prueba5_sub_backend.log`, `pc_actuador_n2.log`, `rpi_lider.log`, `pc_lider.log`, `rpi_teclado_n1.log`
  - `acl_y_rechazos.png` *(captura de logs)*
