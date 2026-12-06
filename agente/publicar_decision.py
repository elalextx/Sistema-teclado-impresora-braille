#!/usr/bin/env python3
"""Valida agente/decision.json contra politicas.json y lo publica por MQTT.

Usa el usuario MQTT 'agente' (solo tiene permiso en actuador/+/cmd y agente/decision).
Si hubo una orden manual en los últimos 10 minutos, no acciona el actuador y deja
registrada la decisión como bloqueada.

Uso: python agente/publicar_decision.py [ruta_decision.json]
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parent.parent
AQUI = Path(__file__).resolve().parent
FORMATO = "%Y-%m-%dT%H:%M:%SZ"


def leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


def validar_decision(decision, politicas, ahora):
    if decision.get("actuador") != politicas["actuador"]:
        raise ValueError("actuador no permitido por las políticas")
    if decision.get("accion") not in politicas["acciones_permitidas"]:
        raise ValueError("acción no permitida por las políticas")
    for campo in ("id", "ts", "expira", "origen", "motivo"):
        if not decision.get(campo):
            raise ValueError(f"falta el campo '{campo}'")
    expira = datetime.strptime(decision["expira"], FORMATO).replace(tzinfo=timezone.utc)
    if expira <= ahora:
        raise ValueError("la decisión ya está vencida")


def orden_manual_activa(backend_url):
    try:
        with urllib.request.urlopen(f"{backend_url}/api/estado", timeout=2) as r:
            datos = json.loads(r.read().decode("utf-8"))
        return datos.get("manual_activo_hasta")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def main():
    leer_env()
    ruta_dec = Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI / "decision.json"
    if not ruta_dec.exists():
        sys.exit(f"No existe {ruta_dec}. Ejecuta primero agente/agente.py")

    politicas = json.loads((AQUI / "politicas.json").read_text(encoding="utf-8"))
    decision = json.loads(ruta_dec.read_text(encoding="utf-8"))
    ahora = datetime.now(timezone.utc)

    try:
        validar_decision(decision, politicas, ahora)
    except ValueError as e:
        sys.exit(f"[RECHAZADO] {e}")

    equipo = os.environ.get("MQTT_EQUIPO", "eq05")
    host = os.environ.get("MQTT_HOST", "127.0.0.1")
    puerto = int(os.environ.get("MQTT_PUERTO", "1883"))
    backend_url = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")

    accionar = decision["accion"] in ("imprimir", "detener")
    resultado = "sin accion"

    if accionar:
        hasta = orden_manual_activa(backend_url)
        if hasta:
            accionar = False
            resultado = f"bloqueada por orden manual hasta {hasta}"
            print(f"[AGENTE] {resultado}")
        else:
            resultado = "orden publicada"

    conectado = threading.Event()
    error_conn = []

    def al_conectar(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            error_conn.append(str(reason_code))
        conectado.set()

    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{equipo}-agente-pub")
    cliente.username_pw_set("agente", os.environ.get("MQTT_PASS_AGENTE", ""))
    cliente.on_connect = al_conectar
    cliente.connect(host, puerto, keepalive=15)
    cliente.loop_start()

    if not conectado.wait(5) or error_conn:
        cliente.loop_stop()
        sys.exit(f"[ERROR] No se pudo conectar al broker como agente: {error_conn or 'timeout'}")

    try:
        if accionar:
            topico_cmd = f"micro/{equipo}/actuador/{decision['actuador']}/cmd"
            info_cmd = cliente.publish(topico_cmd, json.dumps(decision, ensure_ascii=False), qos=1)
            info_cmd.wait_for_publish(5)
            print(f"[MQTT] Orden publicada en {topico_cmd}")

        registro = {**decision, "resultado": resultado}
        topico_dec = f"micro/{equipo}/agente/decision"
        info_dec = cliente.publish(topico_dec, json.dumps(registro, ensure_ascii=False), qos=1)
        info_dec.wait_for_publish(5)
        print(f"[MQTT] Decisión registrada en {topico_dec} ({resultado})")
    finally:
        cliente.loop_stop()
        cliente.disconnect()


if __name__ == "__main__":
    main()
