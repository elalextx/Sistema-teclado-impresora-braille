#!/usr/bin/env python3
"""Agente (reglas, sin LLM obligatorio): decide si se imprime un texto corregido.

Soporta dos fuentes de entrada:
  - Local: archivos puente/texto_braille_*_corregido.txt
  - Nube (--desde-hf): resultado validado en Hugging Face (salida/resultado.json)

Si LLM_API_KEY está definida, intenta redactar un breve resumen con Gemini;
si la clave falla o no hay red (prueba de caos 7), pasa a modo reglas y decide igual.
Si DRIVE_WEBHOOK_URL y DRIVE_WEBHOOK_KEY están definidas, envía el informe,
decision.json y la memoria a Google Drive mediante Apps Script.

Uso:
  python agente/agente.py [--textos puente]
  python agente/agente.py --desde-hf
"""
import argparse
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AQUI = Path(__file__).resolve().parent
INFORMES = AQUI / "informes"
FORMATO = "%Y-%m-%dT%H:%M:%SZ"
REPO_HF = "elAlexTx/braille-texto"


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


def buscar_pendiente_hf(memoria):
    token = os.environ.get("HF_TOKEN") or os.environ.get("HF_TOKEN_LECTURA") or os.environ.get("HF_TOKEN_ESCRITURA")
    if not token:
        return None
    from huggingface_hub import hf_hub_download

    ruta = hf_hub_download(
        repo_id=REPO_HF,
        repo_type="dataset",
        filename="salida/resultado.json",
        token=token,
        force_download=True,
    )
    res = json.loads(Path(ruta).read_text(encoding="utf-8"))
    sha = res.get("sha256_entrada", "")[:12]
    if not sha or not res.get("lineas"):
        return None
    nombre = f"texto_braille_{sha}_corregido.txt"
    ya_impresos = {r.get("archivo") for r in memoria if r.get("accion") == "imprimir"}
    if nombre in ya_impresos:
        return None
    return nombre, len(res["lineas"])


def buscar_pendiente_local(textos, memoria):
    ya_impresos = {r.get("archivo") for r in memoria if r.get("accion") == "imprimir"}
    pendientes = [
        p for p in sorted(Path(textos).glob("texto_braille_*_corregido.txt"))
        if p.name not in ya_impresos
    ]
    if not pendientes:
        return None
    archivo = pendientes[0]
    lineas = len([l for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()])
    return archivo.name, lineas


def decidir(pendiente, politicas, memoria, ahora, equipo):
    lim = politicas["limites"]
    base = {
        "id": f"{equipo}-{ahora.strftime('%Y%m%dT%H%M')}",
        "ts": ahora.strftime(FORMATO),
        "actuador": politicas["actuador"],
        "origen": "agente",
        "expira": (ahora + timedelta(seconds=politicas["expira_s"])).strftime(FORMATO),
    }

    if not pendiente:
        return {**base, "accion": "esperar", "motivo": "no hay texto corregido pendiente"}

    en_hora = impresiones_recientes(memoria, ahora, 3600)
    if len(en_hora) >= lim["acciones_por_hora"]:
        return {**base, "accion": "esperar",
                "motivo": f"límite de {lim['acciones_por_hora']} acciones por hora"}
    if en_hora and (ahora - max(en_hora)).total_seconds() < lim["minutos_entre_acciones"] * 60:
        return {**base, "accion": "esperar",
                "motivo": f"tiempo mínimo entre acciones ({lim['minutos_entre_acciones']} min)"}

    nombre, lineas = pendiente
    return {**base, "accion": "imprimir", "archivo": nombre,
            "motivo": f"texto corregido listo ({lineas} línea(s))"}


def redactar_resumen(decision):
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    resumen_reglas = (
        f"Decisión por reglas: {decision['accion']} sobre {decision['actuador']}. "
        f"Motivo: {decision['motivo']}."
    )
    if not api_key:
        return "reglas", resumen_reglas

    try:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={api_key}"
        )
        cuerpo = json.dumps({
            "contents": [{
                "parts": [{
                    "text": f"Resume en una sola oración técnica esta decisión IoT: {json.dumps(decision, ensure_ascii=False)}"
                }]
            }]
        }).encode("utf-8")
        req = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            resp = json.loads(r.read().decode("utf-8"))
        texto = resp["candidates"][0]["content"]["parts"][0]["text"].strip()
        return "llm", texto
    except Exception as e:
        print(f"[AVISO] LLM no disponible ({e.__class__.__name__}), pasando a modo reglas")
        return "reglas (fallback LLM)", resumen_reglas


def enviar_a_drive(payload):
    url = os.environ.get("DRIVE_WEBHOOK_URL", "").strip()
    key = os.environ.get("DRIVE_WEBHOOK_KEY", "").strip()
    if not url or not key:
        print("[DRIVE] DRIVE_WEBHOOK_URL/KEY no configurados; informe guardado solo en local")
        return False
    try:
        cuerpo = json.dumps({"key": key, **payload}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            print(f"[DRIVE] Sincronizado ({r.status})")
            return True
    except Exception as e:
        print(f"[DRIVE] Sin conexión o error ({e}); respaldo mantenido en caché local")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--textos", default=str(RAIZ / "puente"))
    ap.add_argument("--desde-hf", action="store_true", help="lee salida/resultado.json desde Hugging Face")
    args = ap.parse_args()

    leer_env()
    equipo = os.environ.get("MQTT_EQUIPO", "eq05")
    politicas = json.loads((AQUI / "politicas.json").read_text(encoding="utf-8"))
    ruta_memoria = AQUI / "memoria.jsonl"
    memoria = cargar_memoria(ruta_memoria)
    ahora = datetime.now(timezone.utc)

    pendiente = buscar_pendiente_hf(memoria) if args.desde_hf else buscar_pendiente_local(args.textos, memoria)
    decision = decidir(pendiente, politicas, memoria, ahora, equipo)

    if decision["accion"] not in politicas["acciones_permitidas"]:
        decision = {**decision, "accion": "esperar", "motivo": "acción no permitida por las políticas"}

    modo, resumen = redactar_resumen(decision)
    decision["modo"] = modo

    (AQUI / "decision.json").write_text(
        json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    entrada_memoria = {
        "id": decision["id"],
        "ts": decision["ts"],
        "accion": decision["accion"],
        "archivo": decision.get("archivo", ""),
        "motivo": decision["motivo"],
        "modo": modo,
        "resultado": "acierto" if decision["accion"] == "imprimir" else "espera",
    }
    if decision["accion"] == "imprimir":
        with ruta_memoria.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entrada_memoria, ensure_ascii=False) + "\n")

    INFORMES.mkdir(exist_ok=True)
    nombre_inf = f"{decision['id']}.md"
    contenido_inf = (
        f"# Informe del agente · {decision['id']}\n\n"
        f"- **Fecha (UTC):** {decision['ts']}\n"
        f"- **Modo:** {modo}\n"
        f"- **Acción:** {decision['accion']}\n"
        f"- **Actuador:** {decision['actuador']}\n"
        f"- **Archivo:** {decision.get('archivo', '—')}\n"
        f"- **Motivo:** {decision['motivo']}\n"
        f"- **Resumen:** {resumen}\n"
    )
    (INFORMES / nombre_inf).write_text(contenido_inf, encoding="utf-8")

    enviar_a_drive({
        "decision": decision,
        "informe_nombre": nombre_inf,
        "informe_contenido": contenido_inf,
        "memoria_linea": json.dumps(entrada_memoria, ensure_ascii=False),
    })

    print(f"[AGENTE] ({modo}) {decision['accion']}: {decision['motivo']}")
    if decision.get("archivo"):
        print(f"         archivo: {decision['archivo']}")


if __name__ == "__main__":
    main()
