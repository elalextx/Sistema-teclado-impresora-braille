"""Backend: guarda en SQLite lo que llega por MQTT y lo expone por API REST."""
import asyncio
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import paho.mqtt.client as mqtt
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parent.parent
DB = Path(__file__).resolve().parent / "datos.db"

LIMITES = {
    "pulsaciones_total": (0, 10_000_000),
    "intervalo_ms": (0, 86_400_000),
    "caracteres_linea": (0, 10_000),
}
CAMPOS_TEXTO = {
    "patron": 16,
    "tecla": 32,
    "palabra": 200,
    "texto_actual": 1000,
}
ESTADOS_VALIDOS = {"online", "offline"}
ESTADOS_ACTUADOR = {"libre", "imprimiendo", "detenida", "seguro"}
ACTUADORES = {"impresora"}
FORMATO_HORA = "%Y-%m-%dT%H:%M:%SZ"
PRIORIDAD_MANUAL_MIN = 10


def _leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


_leer_env()
EQUIPO = os.environ.get("MQTT_EQUIPO", "eq05")
HOST = os.environ.get("MQTT_HOST", "127.0.0.1")
PUERTO = int(os.environ.get("MQTT_PUERTO", "1883"))
rechazados = 0


# --- Base de datos --------------------------------------------------------
def iniciar_db():
    with closing(sqlite3.connect(DB, timeout=5)) as db:
        with db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS lecturas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nodo TEXT NOT NULL, seq INTEGER NOT NULL,
                    ts TEXT NOT NULL, lecturas TEXT NOT NULL,
                    UNIQUE(nodo, seq, ts)
                );
                CREATE TABLE IF NOT EXISTS estados (
                    nodo TEXT PRIMARY KEY, estado TEXT NOT NULL, ts TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ordenes (
                    id TEXT PRIMARY KEY, ts TEXT NOT NULL, actuador TEXT NOT NULL,
                    accion TEXT NOT NULL, origen TEXT NOT NULL, motivo TEXT, expira TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS decisiones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                    accion TEXT NOT NULL, motivo TEXT, resultado TEXT
                );
                CREATE TABLE IF NOT EXISTS actuadores (
                    actuador TEXT PRIMARY KEY, estado TEXT NOT NULL,
                    detalle TEXT, ts TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cluster (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    lider TEXT NOT NULL, ts TEXT NOT NULL
                );
                """
            )


def ejecutar(sql, params=()):
    with closing(sqlite3.connect(DB, timeout=5)) as db:
        with db:
            db.execute(sql, params)


def consultar(sql, params=()):
    with closing(sqlite3.connect(DB, timeout=5)) as db:
        return db.execute(sql, params).fetchall()


# --- Validación -----------------------------------------------------------
def _hora_valida(texto):
    try:
        datetime.strptime(texto, FORMATO_HORA)
        return True
    except (TypeError, ValueError):
        return False


def validar_telemetria(d, nodo_topico):
    if not isinstance(d, dict):
        raise ValueError("no es un objeto JSON")
    if d.get("nodo") != nodo_topico:
        raise ValueError("el nodo no coincide con el tópico")
    seq = d.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise ValueError("seq inválido")
    if not _hora_valida(d.get("ts")):
        raise ValueError("ts inválido")
    lecturas = d.get("lecturas")
    if not isinstance(lecturas, dict) or not lecturas:
        raise ValueError("lecturas inválidas")
    for clave, valor in lecturas.items():
        if clave in LIMITES:
            if isinstance(valor, bool) or not isinstance(valor, (int, float)):
                raise ValueError(f"{clave} no es numérica")
            minimo, maximo = LIMITES[clave]
            if not minimo <= valor <= maximo:
                raise ValueError(f"{clave} fuera de rango")
        elif clave in CAMPOS_TEXTO:
            if not isinstance(valor, str) or len(valor) > CAMPOS_TEXTO[clave]:
                raise ValueError(f"{clave} de texto inválido")
        else:
            raise ValueError(f"variable desconocida: {clave}")


def manual_activo_hasta():
    filas = consultar("SELECT ts FROM ordenes WHERE origen = 'manual' ORDER BY ts DESC LIMIT 1")
    if not filas:
        return None
    try:
        ts_orden = datetime.strptime(filas[0][0], FORMATO_HORA).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    vence = ts_orden + timedelta(minutes=PRIORIDAD_MANUAL_MIN)
    if datetime.now(timezone.utc) < vence:
        return vence.strftime(FORMATO_HORA)
    return None


# --- MQTT -----------------------------------------------------------------
cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{EQUIPO}-backend")
cliente.username_pw_set("backend", os.environ.get("MQTT_PASS_BACKEND", ""))
cliente.reconnect_delay_set(min_delay=1, max_delay=10)


def al_conectar(c, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"[MQTT] Conexión rechazada: {reason_code}")
        return
    print("[MQTT] Backend conectado")
    c.subscribe(f"micro/{EQUIPO}/#", qos=1)


def al_mensaje(c, userdata, msg):
    global rechazados
    partes = msg.topic.split("/")
    if len(partes) < 4 or partes[0] != "micro" or partes[1] != EQUIPO:
        return

    try:
        datos = json.loads(msg.payload.decode("utf-8"))
        ahora = datetime.now(timezone.utc).strftime(FORMATO_HORA)

        if len(partes) == 5 and partes[2] == "nodo":
            nodo, tipo = partes[3], partes[4]
            if tipo == "telemetria":
                validar_telemetria(datos, nodo)
                ejecutar(
                    "INSERT OR IGNORE INTO lecturas (nodo, seq, ts, lecturas) VALUES (?,?,?,?)",
                    (nodo, datos["seq"], datos["ts"], json.dumps(datos["lecturas"])),
                )
            elif tipo == "estado":
                if not isinstance(datos, dict) or datos.get("estado") not in ESTADOS_VALIDOS:
                    raise ValueError("estado inválido")
                ejecutar(
                    "INSERT INTO estados (nodo, estado, ts) VALUES (?,?,?) "
                    "ON CONFLICT(nodo) DO UPDATE SET estado=excluded.estado, ts=excluded.ts",
                    (nodo, datos["estado"], ahora),
                )

        elif len(partes) == 5 and partes[2] == "actuador" and partes[4] == "estado":
            actuador = partes[3]
            if not isinstance(datos, dict) or datos.get("estado") not in ESTADOS_ACTUADOR:
                raise ValueError("estado de actuador inválido")
            detalle = str(datos.get("detalle", ""))[:120]
            ejecutar(
                "INSERT INTO actuadores (actuador, estado, detalle, ts) VALUES (?,?,?,?) "
                "ON CONFLICT(actuador) DO UPDATE SET estado=excluded.estado, "
                "detalle=excluded.detalle, ts=excluded.ts",
                (actuador, datos["estado"], detalle, ahora),
            )

        elif len(partes) == 4 and partes[2] == "agente" and partes[3] == "decision":
            if not isinstance(datos, dict) or not isinstance(datos.get("accion"), str):
                raise ValueError("decisión inválida")
            ts_dec = datos.get("ts") if _hora_valida(datos.get("ts")) else ahora
            ejecutar(
                "INSERT INTO decisiones (ts, accion, motivo, resultado) VALUES (?,?,?,?)",
                (ts_dec, datos["accion"], str(datos.get("motivo", "")),
                 str(datos.get("resultado", "registrada"))),
            )

        elif len(partes) == 4 and partes[2] == "cluster" and partes[3] == "lider":
            if not isinstance(datos, dict) or not isinstance(datos.get("lider"), str):
                raise ValueError("latido de líder inválido")
            ts_lid = datos.get("ts") if _hora_valida(datos.get("ts")) else ahora
            ejecutar(
                "INSERT INTO cluster (id, lider, ts) VALUES (1,?,?) "
                "ON CONFLICT(id) DO UPDATE SET lider=excluded.lider, ts=excluded.ts",
                (datos["lider"], ts_lid),
            )

    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as e:
        rechazados += 1
        print(f"[MQTT] Mensaje rechazado en {msg.topic}: {e}")


cliente.on_connect = al_conectar
cliente.on_message = al_mensaje


# --- API ------------------------------------------------------------------
@asynccontextmanager
async def ciclo_de_vida(app):
    iniciar_db()
    cliente.connect_async(HOST, PUERTO, keepalive=15)
    cliente.loop_start()
    yield
    cliente.loop_stop()
    cliente.disconnect()


app = FastAPI(title="Backend teclado Braille", lifespan=ciclo_de_vida)


@app.get("/api/salud")
def salud():
    try:
        consultar("SELECT 1")
        base = "ok"
    except sqlite3.Error:
        base = "error"
    return {
        "backend": "ok",
        "broker": "conectado" if cliente.is_connected() else "desconectado",
        "base": base,
        "mensajes_rechazados": rechazados,
    }


@app.get("/api/lecturas")
def lecturas(
    nodo: str | None = Query(None, max_length=32),
    desde: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$"),
    limite: int = Query(200, ge=1, le=1000),
):
    sql = "SELECT nodo, seq, ts, lecturas FROM lecturas WHERE 1=1"
    params = []
    if nodo:
        sql += " AND nodo = ?"
        params.append(nodo)
    if desde:
        sql += " AND ts >= ?"
        params.append(desde)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limite)
    return [
        {"nodo": n, "seq": s, "ts": t, "lecturas": json.loads(l)}
        for n, s, t, l in consultar(sql, params)
    ]


@app.get("/api/estado")
def estado():
    ultimas = dict(consultar("SELECT nodo, MAX(ts) FROM lecturas GROUP BY nodo"))
    fila_lider = consultar("SELECT lider, ts FROM cluster WHERE id = 1")
    lider = {"maquina": fila_lider[0][0], "ts": fila_lider[0][1]} if fila_lider else None
    fila_dec = consultar(
        "SELECT ts, accion, motivo, resultado FROM decisiones ORDER BY id DESC LIMIT 1"
    )
    ultima_dec = (
        {"ts": a, "accion": b, "motivo": c, "resultado": d}
        for a, b, c, d in fila_dec
    )
    return {
        "nodos": [
            {"nodo": n, "estado": e, "cambio": t, "ultima_lectura": ultimas.get(n)}
            for n, e, t in consultar("SELECT nodo, estado, ts FROM estados")
        ],
        "lider": lider,
        "actuadores": [
            {"actuador": a, "estado": e, "detalle": d, "ts": t}
            for a, e, d, t in consultar("SELECT actuador, estado, detalle, ts FROM actuadores")
        ],
        "ultima_decision": next(ultima_dec, None),
        "manual_activo_hasta": manual_activo_hasta(),
    }


def _ultimas_lecturas(limite=60):
    filas = consultar(
        "SELECT nodo, seq, ts, lecturas FROM lecturas ORDER BY id DESC LIMIT ?", (limite,)
    )
    return [
        {"nodo": n, "seq": s, "ts": t, "lecturas": json.loads(l)}
        for n, s, t, l in reversed(filas)
    ]


def _foto():
    return {
        "salud": salud(),
        "estado": estado(),
        "lecturas": _ultimas_lecturas(),
        "decisiones": decisiones(10),
    }


@app.get("/api/stream")
async def stream():
    """Datos en tiempo real (Server-Sent Events): una foto del sistema por segundo."""

    async def generador():
        while True:
            foto = await asyncio.to_thread(_foto)
            yield f"data: {json.dumps(foto)}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        generador(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(RAIZ / "frontend" / "index.html")


class OrdenManual(BaseModel):
    accion: Literal["imprimir", "detener"]
    archivo: str | None = Field(
        None, max_length=80, pattern=r"^texto_braille_[0-9_]+(_corregido)?\.txt$"
    )


def exigir_token(authorization: str | None = Header(None)):
    esperado = os.environ.get("API_TOKEN", "")
    if not esperado:
        raise HTTPException(status_code=503, detail="API_TOKEN no configurado")
    dado = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(dado.encode(), esperado.encode()):
        raise HTTPException(status_code=401, detail="token inválido")


@app.post("/api/actuador/{nombre}", dependencies=[Depends(exigir_token)])
def orden_manual(nombre: str, orden: OrdenManual):
    if nombre not in ACTUADORES:
        raise HTTPException(status_code=404, detail="actuador desconocido")
    if not cliente.is_connected():
        raise HTTPException(status_code=503, detail="broker desconectado")

    ahora = datetime.now(timezone.utc)
    id_orden = f"{EQUIPO}-{ahora.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(2)}"
    expira = (ahora + timedelta(seconds=60)).strftime(FORMATO_HORA)
    mensaje = {
        "id": id_orden,
        "actuador": nombre,
        "accion": orden.accion,
        "origen": "manual",
        "motivo": "orden manual desde el panel",
        "expira": expira,
    }
    if orden.archivo:
        mensaje["archivo"] = orden.archivo

    info = cliente.publish(f"micro/{EQUIPO}/actuador/{nombre}/cmd", json.dumps(mensaje), qos=1)
    if info.rc != mqtt.MQTT_ERR_SUCCESS:
        raise HTTPException(status_code=503, detail="no se pudo publicar la orden")

    ejecutar(
        "INSERT INTO ordenes (id, ts, actuador, accion, origen, motivo, expira) VALUES (?,?,?,?,?,?,?)",
        (id_orden, ahora.strftime(FORMATO_HORA), nombre, orden.accion, "manual",
         mensaje["motivo"], expira),
    )
    return {"id": id_orden, "expira": expira}


@app.get("/api/decisiones")
def decisiones(limite: int = Query(20, ge=1, le=200)):
    filas = consultar(
        "SELECT ts, accion, motivo, resultado FROM decisiones ORDER BY id DESC LIMIT ?",
        (limite,),
    )
    return [{"ts": a, "accion": b, "motivo": c, "resultado": d} for a, b, c, d in filas]
