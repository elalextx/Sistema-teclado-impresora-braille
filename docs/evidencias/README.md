# Evidencias de validación del sistema distribuido Braille

> **Nota:** Las 7 pruebas documentadas el `2026-12-05` se ejecutaron inicialmente bajo el identificador base `eq07`; posteriormente el sistema completo (código, ACL, bridge, `.env` y carpeta de Drive) se migró a `eq05` (Grupo 5) y se validó el tráfico bajo `micro/eq05/#`.

Resultados de las 7 pruebas ejecutadas el `2026-12-05` sobre el clúster distribuido (Raspberry Pi `n1` líder prioridad 1 + PC `n2` respaldo prioridad 2, puente MQTT sobre túnel SSH `autossh`, nube BETO/Hugging Face, agente en GitHub Actions y sincronización con Google Drive).

| # | Prueba | Carpeta | Métrica / resultado clave | Estado |
| :-: | :--- | :--- | :--- | :-: |
| 1 | Desconexión física USB del Arduino `n1` | `01_desconexion_usb_n1/` | Detección de caída en `< 1 ms` (`02:35:05.344`, límite `< 30 s`); `n2` continuó `online` y `libre` | Aprobada |
| 2 | Apagado real de la máquina líder (`rpi`) y retorno | `02_apagado_lider_rpi/` | Failover a `pc` en `15.89 s` (`< 30 s`); retorno limpio a `rpi` (`03:21:07.698`) sin dos líderes simultáneos | Aprobada |
| 3 | Caída de Mosquitto en RPi y cola local | `03_caida_mosquitto_cola/` | 7 pulsaciones (`seq 2..8`) persistidas en `cola_mqtt.jsonl`; entrega en orden FIFO en `13 ms` sin huecos al reiniciar el broker | Aprobada |
| 4 | Corte de internet manteniendo red local | `04_sin_internet/` | Caída automática a `pyspellchecker` (`Enter`) y `corrector_local.py` (`FINALIZAR`); red local y panel operativos; limitación del agente en nube documentada | Aprobada |
| 5 | Seguridad ACL MQTT, orden vencida y duplicada | `05_acl_y_orden_vencida/` | `Denied PUBLISH` (`rc135`) al usuario `agente` en telemetría; descarte de orden vencida (`ord-vencida-05`) y repetida (`ord-dup-05`) | Aprobada |
| 6 | Ciclo completo del agente en nube | `06_condicion_agente/` | Braille -> BETO -> `agente.yml` (Run `47494169280`, fallback a reglas) -> informe `eq07-20261205T0728.md` en Drive (`200`) -> actuación `n2` (`imprimiendo` -> `libre`) | Aprobada |
| 7 | Prioridad de orden manual sobre el agente (10 min) | `07_orden_manual_prioridad/` | Orden manual `Detener` bloqueó decisión `imprimir` (Run `47495414812`) hasta `07:50:20Z`; actuador permaneció `detenida` y bloqueo quedó auditado en el panel | Aprobada |
