#!/usr/bin/env python3
"""Elección de líder y latido del clúster (Raspberry = prioridad 1, PC = prioridad 2).

- El líder publica un latido retenido cada 5 s en micro/<equipo>/cluster/lider.
- Si el respaldo no recibe latido durante 15 s, asume como líder automáticamente.
- Si vuelve una máquina con mayor prioridad (número menor), el respaldo cede el
  liderazgo de inmediato (evita dos líderes simultáneos).
- Solo el líder ejecuta la exportación periódica del último texto cada 10 min.

Uso:
  En la Raspberry Pi: python puente/lider.py --maquina rpi --prioridad 1
  En el PC respaldo:  python puente/lider.py --maquina pc  --prioridad 2
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parent.parent
FORMATO = "%Y-%m-%dT%H:%M:%SZ"
LATIDO_S = 5
TIMEOUT_LIDER_S = 15
EXPORTAR_CADA_S = 600


def leer_env():
    ruta = RAIZ / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


class GestorLider:
    def __init__(self, maquina, prioridad):
        leer_env()
        self.maquina = maquina
        self.prioridad = prioridad
        self.equipo = os.environ.get("MQTT_EQUIPO", "eq05")
        self.host = os.environ.get("MQTT_HOST", "127.0.0.1")
        self.puerto = int(os.environ.get("MQTT_PUERTO", "1883"))
        self.topico = f"micro/{self.equipo}/cluster/lider"

        self.soy_lider = (prioridad == 1)
        self.lider_actual = maquina if self.soy_lider else None
        self.ultimo_latido_remoto = time.monotonic()
        self.ultima_exportacion = 0.0
        self.ultimo_archivo_subido = None
        self._lock = threading.Lock()

        self.cliente = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"{self.equipo}-lider-{maquina}"
        )
        self.cliente.username_pw_set("lider", os.environ.get("MQTT_PASS_LIDER", ""))
        self.cliente.on_connect = self._al_conectar
        self.cliente.on_message = self._al_mensaje
        self.cliente.reconnect_delay_set(min_delay=1, max_delay=10)

    def _al_conectar(self, c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"[CLÚSTER] Conexión rechazada: {reason_code}")
            return
        print(f"[CLÚSTER] {self.maquina} (prioridad {self.prioridad}) conectado")
        c.subscribe(self.topico, qos=1)

    def _al_mensaje(self, c, userdata, msg):
        try:
            datos = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        otro = datos.get("lider")
        prio_otro = int(datos.get("prioridad", 99))
        if not otro or otro == self.maquina:
            return

        # Ignorar mensajes retenidos viejos al arrancar (> 12 s de antigüedad)
        try:
            ts = datetime.strptime(datos["ts"], FORMATO).replace(tzinfo=timezone.utc)
            edad = (datetime.now(timezone.utc) - ts).total_seconds()
            if edad > 12:
                return
        except (KeyError, ValueError):
            return

        with self._lock:
            self.ultimo_latido_remoto = time.monotonic()
            self.lider_actual = otro
            # Si llega un latido de mayor prioridad (o igual), cedo el liderazgo
            if self.soy_lider and prio_otro <= self.prioridad:
                self.soy_lider = False
                print(f"[CLÚSTER] Cedo liderazgo a '{otro}' (prioridad {prio_otro})")

    def _publicar_latido(self):
        payload = json.dumps({
            "lider": self.maquina,
            "prioridad": self.prioridad,
            "ts": datetime.now(timezone.utc).strftime(FORMATO),
        })
        self.cliente.publish(self.topico, payload, qos=1, retain=True)

    def _exportar_si_corresponde(self):
        ahora = time.monotonic()
        if ahora - self.ultima_exportacion < EXPORTAR_CADA_S:
            return
        self.ultima_exportacion = ahora
        archivos = sorted((RAIZ / "puente").glob("texto_braille_*.txt"))
        archivos = [a for a in archivos if not a.name.endswith("_corregido.txt")]
        if not archivos:
            return
        reciente = archivos[-1]
        if reciente.name == self.ultimo_archivo_subido:
            return
        print(f"[LÍDER] Exportando {reciente.name} a Hugging Face...")
        r = subprocess.run(
            [sys.executable, str(RAIZ / "modelo" / "subir_texto.py"), str(reciente)],
            cwd=RAIZ, timeout=60,
        )
        if r.returncode == 0:
            self.ultimo_archivo_subido = reciente.name

    def correr(self):
        self.cliente.connect_async(self.host, self.puerto, keepalive=15)
        self.cliente.loop_start()
        try:
            while True:
                with self._lock:
                    if not self.soy_lider:
                        sin_latido = time.monotonic() - self.ultimo_latido_remoto
                        if sin_latido >= TIMEOUT_LIDER_S:
                            self.soy_lider = True
                            self.lider_actual = self.maquina
                            print(f"[CLÚSTER] Sin latido por {int(sin_latido)} s -> '{self.maquina}' ASUME COMO LÍDER")
                    es_lider = self.soy_lider

                if es_lider and self.cliente.is_connected():
                    self._publicar_latido()
                    print(f"[LÍDER] {self.maquina} -> latido enviado")
                    try:
                        self._exportar_si_corresponde()
                    except Exception as e:
                        print(f"[LÍDER] Error en exportación periódica: {e}")
                time.sleep(LATIDO_S)
        except KeyboardInterrupt:
            print(f"\n[CLÚSTER] {self.maquina} detenido.")
        finally:
            self.cliente.loop_stop()
            self.cliente.disconnect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maquina", required=True, help="nombre del nodo del clúster (rpi o pc)")
    ap.add_argument("--prioridad", type=int, required=True, help="1 = principal (rpi), 2 = respaldo (pc)")
    args = ap.parse_args()
    GestorLider(args.maquina, args.prioridad).correr()


if __name__ == "__main__":
    main()
