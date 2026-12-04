# Arquitectura implementada · Equipo eq07

```mermaid
flowchart TB
  subgraph Nube["Nube (planes gratuitos · solo conexiones salientes)"]
    HF["Hugging Face (privado)\nelAlexTx/braille-texto"]
    GHA["GitHub Actions\n1) pruebas.yml\n2) beto.yml (BETO)\n3) agente.yml (Reglas)"]
    GD["Google Drive\nAgente_eq07/\n(politicas, memoria, informes)"]
    HF <--> GHA
    GHA -->|Apps Script| GD
  end

  subgraph Lab["Red local"]
    RPI["Raspberry Pi (Líder, prioridad 1)\nMosquitto 127.0.0.1:1883 + ACL\nBackend FastAPI + SQLite\nlider.py (latido 5s) + teclado_braille.py"]
    PC["PC CachyOS (Respaldo, prioridad 2)\nMosquitto + Bridge -> 127.0.0.1:1884\nBackend FastAPI + SQLite\nlider.py (failover 15s) + actuador_n2.py"]
    A1["Arduino n1\nTeclado Braille (9 botones)\nUSB serie · millis()"]
    A2["Arduino n2 / Actuador\nImpresora Braille (5 V)\nModo seguro 60 s"]
    DASH["Dashboard Web\nfrontend/index.html (SSE)\nhttp://localhost:8000"]

    A1 -->|USB| RPI
    A2 <-->|USB / MQTT| PC
    PC <-->|"Túnel autossh -L 1884:127.0.0.1:1883\nBridge micro/eq07/#"| RPI
    DASH <--> RPI
    DASH <--> PC
  end

  RPI -->|"subir_texto.py / gh workflow run"| GHA
  RPI -->|"bajar_resultado.py (SHA-256)"| HF
```

## Adaptaciones respecto a la arquitectura mínima (acordadas con el docente)
- **Modelo en la nube:** en lugar de predecir una variable física continua, el sistema usa BETO (`dccuchile/bert-base-spanish-wwm-cased`) en GitHub Actions para corregir ortografía contextual del texto Braille, con respaldo local conservador por reglas (`modelo/corrector_local.py`) si falla internet.
- **Canal SSH:** el bridge MQTT entre PC y Raspberry viaja por un túnel `autossh` con claves `ed25519` y `PasswordAuthentication no`, evitando abrir el puerto 1883 a la red local.