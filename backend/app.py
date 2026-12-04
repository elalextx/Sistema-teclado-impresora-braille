"""Backend: guarda en SQLite lo que llega por MQTT y lo expone por API REST."""
import asyncio
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, StreamingResponse

RAIZ = Path(__file__).resolve().parent.parent
DB = Path(__file__).resolve().parent / "datos.db"

# Variables permitidas y su rango válido (mín, máx). Todo lo demás se rechaza.
LIMITES = {
    "pulsaciones_total": (0, 10_000_000),
    "intervalo_ms": (0, 86_400_000),
    "caracteres_linea": (0, 10_000),
}
ESTADOS_VALIDOS = {"online", "offline"}


def _leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


_leer_env()
EQUIPO = os.environ.get("MQTT_EQUIPO", "eq07")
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
        datetime.strptime(texto, "%Y-%m-%dT%H:%M:%SZ")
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
        if clave not in LIMITES:
            raise ValueError(f"variable desconocida: {clave}")
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            raise ValueError(f"{clave} no es numérica")
        minimo, maximo = LIMITES[clave]
        if not minimo <= valor <= maximo:
            raise ValueError(f"{clave} fuera de rango")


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
    # micro / eqXX / nodo / <id> / telemetria | estado
    if len(partes) != 5 or partes[2] != "nodo":
        return
    nodo, tipo = partes[3], partes[4]
    try:
        datos = json.loads(msg.payload.decode("utf-8"))
        ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
    return {
        "nodos": [
            {"nodo": n, "estado": e, "cambio": t, "ultima_lectura": ultimas.get(n)}
            for n, e, t in consultar("SELECT nodo, estado, ts FROM estados")
        ]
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
    return {"salud": salud(), "estado": estado(), "lecturas": _ultimas_lecturas()}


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
    return FileResponse(Path(__file__).resolve().parent / "static" / "index.html")


# --- Orden manual y decisiones --------------------------------------------
import hmac
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field

ACTUADORES = {"impresora"}
FORMATO_HORA = "%Y-%m-%dT%H:%M:%SZ"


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
