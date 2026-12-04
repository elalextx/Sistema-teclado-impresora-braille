"""Puente del teclado hacia MQTT (nodo n1).

Publica la telemetría de cada pulsación en micro/<equipo>/nodo/<id>/telemetria.
Si el broker no responde, guarda los mensajes en una cola local (archivo)
y los reenvía, en orden, cuando vuelve la conexión.
Publica el estado del nodo (retenido) con Last Will: 'offline' si se cae.
Nunca detiene el teclado: ante cualquier error del broker solo encola.
"""
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parent.parent
COLA = Path(__file__).resolve().parent / "cola_mqtt.jsonl"


def _leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


class PuenteMQTT:
    def __init__(self, nodo="n1"):
        _leer_env()
        self.nodo = nodo
        self.equipo = os.environ.get("MQTT_EQUIPO", "eq07")
        self.host = os.environ.get("MQTT_HOST", "127.0.0.1")
        self.puerto = int(os.environ.get("MQTT_PUERTO", "1883"))
        self.base = f"micro/{self.equipo}/nodo/{nodo}"
        self.seq = 0
        self._lock = threading.RLock()

        self.cliente = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"{self.equipo}-{nodo}"
        )
        self.cliente.username_pw_set("nodo", os.environ.get("MQTT_PASS_NODO", ""))
        self.cliente.will_set(
            f"{self.base}/estado", self._estado("offline"), qos=1, retain=True
        )
        self.cliente.on_connect = self._al_conectar
        self.cliente.reconnect_delay_set(min_delay=1, max_delay=10)

    def _estado(self, estado):
        return json.dumps({"nodo": self.nodo, "estado": estado})

    def iniciar(self):
        try:
            self.cliente.connect_async(self.host, self.puerto, keepalive=15)
            self.cliente.loop_start()
        except Exception as e:
            print(f"[MQTT] No se pudo iniciar: {e}")

    def detener(self):
        try:
            if self.cliente.is_connected():
                info = self.cliente.publish(
                    f"{self.base}/estado", self._estado("offline"), qos=1, retain=True
                )
                info.wait_for_publish(2)
            self.cliente.loop_stop()
            self.cliente.disconnect()
        except Exception:
            pass

    def _al_conectar(self, cliente, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"[MQTT] Conexión rechazada: {reason_code}")
            return
        print("[MQTT] Conectado al broker")
        cliente.publish(f"{self.base}/estado", self._estado("online"), qos=1, retain=True)
        with self._lock:
            self._vaciar_cola()

    def publicar_telemetria(self, lecturas):
        """Agrega seq y hora UTC, y publica (o encola si el broker no responde)."""
        with self._lock:
            self.seq += 1
            mensaje = {
                "nodo": self.nodo,
                "seq": self.seq,
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "lecturas": lecturas,
            }
            texto = json.dumps(mensaje, ensure_ascii=False)
            if COLA.exists() and COLA.stat().st_size > 0:
                # hay mensajes viejos esperando: respetar el orden
                self._encolar(texto)
                self._vaciar_cola()
            elif not self._publicar(texto):
                self._encolar(texto)

    def _publicar(self, texto):
        try:
            if not self.cliente.is_connected():
                return False
            info = self.cliente.publish(f"{self.base}/telemetria", texto, qos=1)
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception:
            return False

    def _encolar(self, texto):
        with COLA.open("a", encoding="utf-8") as f:
            f.write(texto + "\n")

    def _vaciar_cola(self):
        if not COLA.exists():
            return
        lineas = [l for l in COLA.read_text(encoding="utf-8").splitlines() if l.strip()]
        pendientes = []
        for i, linea in enumerate(lineas):
            if not self._publicar(linea):
                pendientes = lineas[i:]
                break
        if pendientes:
            COLA.write_text("\n".join(pendientes) + "\n", encoding="utf-8")
        else:
            COLA.unlink(missing_ok=True)
