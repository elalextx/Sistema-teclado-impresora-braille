#!/usr/bin/env python3
"""Agente (reglas, sin LLM): decide si se imprime un texto corregido.

Observa los textos corregidos pendientes, aplica las políticas y deja su
decisión en decision.json. No acciona nada por sí mismo: el puente del
líder valida la decisión y la publica.
Nunca cambia firmware ni umbrales de un nodo.

Uso: python agente/agente.py [--textos puente]
"""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def cargar_memoria(ruta):
    registros = []
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                try:
                    registros.append(json.loads(linea))
                except json.JSONDecodeError:
                    pass
    return registros


def impresiones_recientes(memoria, ahora, ventana_s):
    fechas = []
    for r in memoria:
        if r.get("accion") != "imprimir":
            continue
        try:
            ts = datetime.strptime(r["ts"], FORMATO).replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        if (ahora - ts).total_seconds() <= ventana_s:
            fechas.append(ts)
    return fechas


def decidir(textos, politicas, memoria, ahora, equipo):
    lim = politicas["limites"]
    ya_impresos = {r.get("archivo") for r in memoria if r.get("accion") == "imprimir"}
    pendientes = [
        p for p in sorted(Path(textos).glob("texto_braille_*_corregido.txt"))
        if p.name not in ya_impresos
    ]

    base = {
        "id": f"{equipo}-{ahora.strftime('%Y%m%dT%H%M%S')}",
        "ts": ahora.strftime(FORMATO),
        "actuador": politicas["actuador"],
        "origen": "agente",
        "expira": (ahora + timedelta(seconds=politicas["expira_s"])).strftime(FORMATO),
    }

    if not pendientes:
        return {**base, "accion": "esperar", "motivo": "no hay texto corregido pendiente"}

    en_hora = impresiones_recientes(memoria, ahora, 3600)
    if len(en_hora) >= lim["acciones_por_hora"]:
        return {**base, "accion": "esperar",
                "motivo": f"límite de {lim['acciones_por_hora']} acciones por hora"}
    if en_hora and (ahora - max(en_hora)).total_seconds() < lim["minutos_entre_acciones"] * 60:
        return {**base, "accion": "esperar",
                "motivo": f"tiempo mínimo entre acciones ({lim['minutos_entre_acciones']} min)"}

    archivo = pendientes[0]
    lineas = len([l for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()])
    return {**base, "accion": "imprimir", "archivo": archivo.name,
            "motivo": f"texto corregido listo ({lineas} línea(s))"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--textos", default=str(RAIZ / "puente"))
    args = ap.parse_args()

    leer_env()
    equipo = os.environ.get("MQTT_EQUIPO", "eq07")
    politicas = json.loads((AQUI / "politicas.json").read_text(encoding="utf-8"))
    ruta_memoria = AQUI / "memoria.jsonl"
    memoria = cargar_memoria(ruta_memoria)

    decision = decidir(args.textos, politicas, memoria, datetime.now(timezone.utc), equipo)

    # guardarraíl: solo acciones permitidas
    if decision["accion"] not in politicas["acciones_permitidas"]:
        decision = {**decision, "accion": "esperar", "motivo": "acción no permitida por las políticas"}

    (AQUI / "decision.json").write_text(
        json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if decision["accion"] == "imprimir":
        with ruta_memoria.open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: decision[k] for k in ("ts", "accion", "archivo", "motivo", "id")},
                               ensure_ascii=False) + "\n")

    print(f"[AGENTE] {decision['accion']}: {decision['motivo']}")
    if decision.get("archivo"):
        print(f"         archivo: {decision['archivo']}")


if __name__ == "__main__":
    main()
