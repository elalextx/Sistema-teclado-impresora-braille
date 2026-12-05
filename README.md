# Sistema teclado-impresora Braille (Solemne 3 · Microprocesadores · eq07)

Teclado Braille de 9 pulsadores con corrección contextual en la nube (BETO), arquitectura IoT redundante (Raspberry Pi + PC) sobre MQTT y SSH, backend FastAPI con SQLite, panel web en tiempo real y agente basado en reglas con registro en Google Drive.

## Enlaces
- **Carpeta de Google Drive del agente (`Agente_eq07/`):** [Abrir carpeta](https://drive.google.com/drive/folders/1gfZUWK8JI7bGWRauV0Ad4e400gQL6wbG?usp=sharing). Contiene `politicas.json`, `agente.md`, `decision.json`, `memoria.jsonl` y la subcarpeta `informes/`, sincronizados desde `agente/` mediante Apps Script.
- **Ficha del proyecto:** [`docs/ficha.md`](docs/ficha.md)
- **Arquitectura:** [`docs/arquitectura.md`](docs/arquitectura.md) · **Seguridad SSH:** [`docs/ssh.md`](docs/ssh.md)


## Arquitectura
Ver diagrama completo en [`docs/arquitectura.md`](docs/arquitectura.md) y detalle de seguridad SSH en [`docs/ssh.md`](docs/ssh.md).

- **Firmware (`firmware/`):** `nodo_teclado.ino` (Arduino n1, 9 botones con `millis()`, salida JSON) y `nodo_actuador.ino` (Arduino n2, actuador 5 V con descarte de órdenes vencidas/repetidas y modo seguro a los 60 s).
- **Puente y clúster (`puente/`):** `teclado_braille.py`, `mqtt_puente.py` (cola local ante caída del broker + Last Will), `actuador_n2.py` y `lider.py` (latido cada 5 s, failover automático a los 15 s).
- **Broker (`broker/`):** Mosquitto en `127.0.0.1:1883` con `allow_anonymous false`, ACL de mínimo privilegio y bridge sobre túnel `autossh`.
- **Backend y Frontend (`backend/`, `frontend/`):** FastAPI + SQLite + SSE (`/api/stream`), 6 rutas REST, 11 pruebas automáticas en CI y dashboard en `frontend/index.html` con orden manual (prioridad de 10 min) y avisos de sistema degradado.
- **Modelo en la nube (`modelo/`):** BETO en GitHub Actions (`beto.yml`) conectado al dataset privado `elAlexTx/braille-texto` en Hugging Face, con validación SHA-256 y respaldo local sin internet (`corrector_local.py`).
- **Agente (`agente/`):** `agente.py` (reglas sin LLM obligatorio, fallback automático si falla la clave LLM), `politicas.json`, `publicar_decision.py` y sincronización hacia Google Drive (`Agente_eq07/`) mediante Apps Script.

## Tópicos MQTT (`micro/eq07/...`)
| Tópico | Publica | Se suscribe | QoS | Retenido |
|---|---|---|---|---|
| `micro/eq07/nodo/{id}/telemetria` | Puente (`nodo`) | Backend | 1 | No |
| `micro/eq07/nodo/{id}/estado` | Puente (`nodo`, Last Will) | Backend | 1 | Sí |
| `micro/eq07/cluster/lider` | Líder (`lider`, cada 5 s) | Respaldo, Backend, Actuador | 1 | Sí |
| `micro/eq07/actuador/impresora/cmd` | Agente / Backend | Actuador (`nodo`) | 1 | No |
| `micro/eq07/actuador/impresora/estado` | Actuador (`nodo`) | Backend | 1 | Sí |
| `micro/eq07/agente/decision` | Agente (`agente`) | Backend | 1 | No |

## Credenciales necesarias (sin valores reales)
Todas las claves se guardan localmente en `.env` (ignorado por Git) y en **GitHub Secrets**. Ver plantilla en [`.env.example`](.env.example):
- **Local (`.env`):** `HF_TOKEN_ESCRITURA`, `MQTT_EQUIPO`, `MQTT_PASS_NODO`, `MQTT_PASS_BACKEND`, `MQTT_PASS_AGENTE`, `MQTT_PASS_LIDER`, `MQTT_PASS_BRIDGE`, `API_TOKEN`, `DRIVE_WEBHOOK_URL`, `DRIVE_WEBHOOK_KEY`, `LLM_API_KEY` (opcional).
- **GitHub Secrets:** `HF_TOKEN_LECTURA`, `HF_TOKEN_ESCRITURA_ACTIONS`, `DRIVE_WEBHOOK_URL`, `DRIVE_WEBHOOK_KEY`, `LLM_API_KEY`.

## Instalación rápida
1. Crear `.env` a partir de `.env.example` y generar `broker/passwd` con `mosquitto_passwd` para los usuarios `nodo`, `backend`, `agente`, `lider` y `bridge`.
2. En PC: `python -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt -r puente/requirements.txt`.
3. En Raspberry Pi (liviano, sin `torch`): `python3 -m venv .venv && source .venv/bin/activate && pip install -r puente/requirements-rpi.txt -r backend/requirements.txt`.
4. Levantar en la Pi: `mosquitto -c broker/mosquitto.conf`, `uvicorn backend.app:app --host 0.0.0.0 --port 8000` y `python puente/lider.py --maquina rpi --prioridad 1`.
5. Levantar en el PC: túnel `autossh -M 0 -N -L 1884:127.0.0.1:1883 rpi-braille`, `./broker/generar_bridge.sh 127.0.0.1 1884 && mosquitto -c broker/mosquitto_bridge.conf`, `uvicorn backend.app:app --host 0.0.0.0 --port 8000` y `python puente/lider.py --maquina pc --prioridad 2`.

## Workflows de GitHub Actions
- `.github/workflows/pruebas.yml`: ejecuta las 11 pruebas de `pytest` sobre la API.
- `.github/workflows/beto.yml`: descarga el texto desde Hugging Face, corre BETO y publica `salida/resultado.json`.
- `.github/workflows/agente.yml`: ejecuta `agente/agente.py --desde-hf` y sincroniza `decision.json`, `memoria.jsonl` e `informes/` en Google Drive.

## Uso de herramientas de IA
Se utilizaron asistentes de IA (Claude y Gemini) como apoyo para el diseño de la arquitectura distribuida, configuración de SSH/Mosquitto, refactorización del firmware a `millis()` y generación de pruebas unitarias. Todo el código fue revisado, probado en hardware/red real y comprendido por el equipo.

## Enlaces
- **Carpeta de Google Drive del agente:** [Abrir carpeta](https://drive.google.com/drive/folders/1gfZUWK8JI7bGWRauV0Ad4e400gQL6wbG?usp=sharing)
