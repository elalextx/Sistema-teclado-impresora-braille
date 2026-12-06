#!/usr/bin/env python3
"""Puente MQTT del nodo n2 (actuador impresora Braille).

Se suscribe a micro/<equipo>/actuador/impresora/cmd y micro/<equipo>/cluster/lider.
Valida órdenes (descarta vencidas y repetidas), las envía al Arduino n2 por USB
(o las simula con --simulado) y publica el estado en actuador/impresora/estado.
Si pasan 60 s sin orden válida ni latido del líder, activa el estado seguro.

Uso:
  python puente/actuador_n2.py --simulado
  python puente/actuador_n2.py --puerto /dev/ttyACM0
"""
import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parent.parent
FORMATO = "%Y-%m-%dT%H:%M:%SZ"


def leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


class PuenteActuador:
    def __init__(self, puerto_serie=None, timeout_seguro=60):
        leer_env()
        self.equipo = os.environ.get("MQTT_EQUIPO", "eq05")
        self.host = os.environ.get("MQTT_HOST", "127.0.0.1")
        self.puerto_mqtt = int(os.environ.get("MQTT_PUERTO", "1883"))
        self.timeout_seguro = timeout_seguro
        self.puerto_serie = puerto_serie
        self.arduino = None
        self.ids_vistos = set()
        self.ultimo_contacto = time.monotonic()
        self.estado_actual = "libre"
        self.activo = True
        self._lock = threading.Lock()

        self.cliente = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"{self.equipo}-n2"
        )
        self.cliente.username_pw_set("nodo", os.environ.get("MQTT_PASS_NODO", ""))
        self.cliente.will_set(
            f"micro/{self.equipo}/nodo/n2/estado",
            json.dumps({"nodo": "n2", "estado": "offline"}),
            qos=1,
            retain=True,
        )
        self.cliente.on_connect = self._al_conectar
        self.cliente.on_message = self._al_mensaje
        self.cliente.reconnect_delay_set(min_delay=1, max_delay=10)

    def _publicar_estado_actuador(self, estado, detalle):
        self.estado_actual = estado
        payload = json.dumps({"actuador": "impresora", "estado": estado, "detalle": detalle})
        self.cliente.publish(
            f"micro/{self.equipo}/actuador/impresora/estado", payload, qos=1, retain=True
        )
        print(f"[ACTUADOR] estado={estado} ({detalle})")

    def _al_conectar(self, c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"[MQTT] Conexión rechazada: {reason_code}")
            return
        print("[MQTT] Nodo n2 conectado")
        c.publish(
            f"micro/{self.equipo}/nodo/n2/estado",
            json.dumps({"nodo": "n2", "estado": "online"}),
            qos=1,
            retain=True,
        )
        self._publicar_estado_actuador("libre", "nodo n2 iniciado")
        c.subscribe(f"micro/{self.equipo}/actuador/impresora/cmd", qos=1)
        c.subscribe(f"micro/{self.equipo}/cluster/lider", qos=1)

    def _al_mensaje(self, c, userdata, msg):
        if msg.topic.endswith("/cluster/lider"):
            with self._lock:
                self.ultimo_contacto = time.monotonic()
                if self.arduino:
                    self.arduino.write(b"LATIDO\n")
                elif self.estado_actual == "seguro":
                    self._publicar_estado_actuador("libre", "latido del lider recibido")
            return

        try:
            orden = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            print("[RECHAZADO] JSON inválido")
            return

        id_orden = str(orden.get("id", "")).strip()
        accion = str(orden.get("accion", "")).strip()
        expira_str = str(orden.get("expira", "")).strip()
        if not id_orden or accion not in ("imprimir", "detener") or not expira_str:
            print("[RECHAZADO] orden incompleta o acción inválida")
            return

        try:
            expira_dt = datetime.strptime(expira_str, FORMATO).replace(tzinfo=timezone.utc)
        except ValueError:
            print("[RECHAZADO] fecha expira inválida")
            return

        ttl_s = int((expira_dt - datetime.now(timezone.utc)).total_seconds())

        # Si hay Arduino real, se envía el comando con ttl_s para que el firmware también valide
        if self.arduino:
            linea = f"CMD|{id_orden}|{accion}|{ttl_s}\n".encode("utf-8")
            self.arduino.write(linea)

        if ttl_s <= 0:
            print(f"[RECHAZADO] orden vencida ({id_orden}, expira={expira_str})")
            return
        if id_orden in self.ids_vistos:
            print(f"[RECHAZADO] orden repetida ({id_orden})")
            return

        with self._lock:
            self.ids_vistos.add(id_orden)
            self.ultimo_contacto = time.monotonic()

        if not self.arduino:
            if accion == "imprimir":
                archivo = orden.get("archivo", "texto pendiente")
                self._publicar_estado_actuador("imprimiendo", f"{id_orden} ({archivo})")
                threading.Timer(
                    5.0,
                    lambda: self._publicar_estado_actuador("libre", f"fin {id_orden}"),
                ).start()
            elif accion == "detener":
                self._publicar_estado_actuador("detenida", f"detenida por {id_orden}")

    def _leer_arduino(self):
        while self.activo and self.arduino:
            raw = self.arduino.readline().decode("utf-8", errors="ignore").strip()
            if not raw:
                continue
            print(f"[ARDUINO n2] {raw}")
            try:
                datos = json.loads(raw)
                if "estado" in datos:
                    self._publicar_estado_actuador(datos["estado"], datos.get("detalle", ""))
            except json.JSONDecodeError:
                pass

    def _vigilar_seguro(self):
        while self.activo:
            time.sleep(2)
            with self._lock:
                sin_contacto = time.monotonic() - self.ultimo_contacto
                if not self.arduino and sin_contacto >= self.timeout_seguro and self.estado_actual != "seguro":
                    self._publicar_estado_actuador(
                        "seguro", f"sin orden ni latido en {self.timeout_seguro} s"
                    )

    def correr(self):
        if self.puerto_serie:
            import serial
            self.arduino = serial.Serial(self.puerto_serie, 9600, timeout=1)
            time.sleep(2)
            threading.Thread(target=self._leer_arduino, daemon=True).start()

        threading.Thread(target=self._vigilar_seguro, daemon=True).start()
        self.cliente.connect_async(self.host, self.puerto_mqtt, keepalive=15)
        self.cliente.loop_start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self.activo = False
            if self.cliente.is_connected():
                info = self.cliente.publish(
                    f"micro/{self.equipo}/nodo/n2/estado",
                    json.dumps({"nodo": "n2", "estado": "offline"}),
                    qos=1,
                    retain=True,
                )
                info.wait_for_publish(2)
            self.cliente.loop_stop()
            self.cliente.disconnect()
            if self.arduino and self.arduino.is_open:
                self.arduino.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", help="puerto USB del Arduino n2 (ej: /dev/ttyACM0)")
    ap.add_argument("--simulado", action="store_true", help="simula el actuador sin Arduino n2")
    ap.add_argument("--timeout-seguro", type=int, default=60)
    args = ap.parse_args()
    if not args.simulado and not args.puerto:
        ap.error("Indica --puerto /dev/ttyACM0 o --simulado")
    PuenteActuador(None if args.simulado else args.puerto, args.timeout_seguro).correr()


if __name__ == "__main__":
    main()
