#!/usr/bin/env python3
"""Baja el resultado de BETO desde Hugging Face y lo valida.

Uso: python modelo/bajar_resultado.py texto.txt [--salida corregido.txt]
Revisa versión, esquema y que el resultado corresponda al texto
enviado (SHA-256). Si algo falla, termina con error.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO = "elAlexTx/braille-texto"


def leer_env():
    ruta = Path(__file__).resolve().parent.parent / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


def validar(resultado, sha_esperado):
    if resultado.get("version") != 1:
        raise ValueError("versión del resultado desconocida")
    for clave in ("modelo", "fecha_utc", "sha256_entrada", "lineas"):
        if clave not in resultado:
            raise ValueError(f"falta el campo '{clave}'")
    if resultado["sha256_entrada"] != sha_esperado:
        raise ValueError("el resultado no corresponde a este texto (el hash no coincide)")
    for linea in resultado["lineas"]:
        if "original" not in linea or not isinstance(linea.get("corregida"), str):
            raise ValueError("línea del resultado mal formada")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("texto")
    ap.add_argument("--salida", help="archivo donde guardar el texto corregido")
    args = ap.parse_args()

    leer_env()
    token = os.environ.get("HF_TOKEN_ESCRITURA")
    if not token:
        sys.exit("Falta HF_TOKEN_ESCRITURA en el archivo .env")

    contenido = Path(args.texto).read_text(encoding="utf-8")
    sha_local = hashlib.sha256(contenido.encode("utf-8")).hexdigest()

    ruta = hf_hub_download(
        repo_id=REPO,
        repo_type="dataset",
        filename="salida/resultado.json",
        token=token,
        force_download=True,
    )
    resultado = json.loads(Path(ruta).read_text(encoding="utf-8"))

    try:
        validar(resultado, sha_local)
    except ValueError as e:
        sys.exit(f"[RECHAZADO] {e}")

    print(f"[OK] Resultado válido ({resultado['fecha_utc']})")
    for linea in resultado["lineas"]:
        print(f"  {linea['original']}  ->  {linea['corregida']}")

    if args.salida:
        corregido = "\n".join(l["corregida"] for l in resultado["lineas"]) + "\n"
        Path(args.salida).write_text(corregido, encoding="utf-8")
        print(f"[OK] Texto corregido guardado en {args.salida}")


if __name__ == "__main__":
    main()
