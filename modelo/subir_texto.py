#!/usr/bin/env python3
"""Sube un texto al dataset privado de Hugging Face (lo hace el líder).

Uso: python modelo/subir_texto.py texto.txt
El token se lee de la variable HF_TOKEN_ESCRITURA (archivo .env).
"""
import os
import sys
from pathlib import Path

from huggingface_hub import HfApi

REPO = "elAlexTx/braille-texto"


def leer_env():
    ruta = Path(__file__).resolve().parent.parent / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.startswith("#"):
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


def main():
    if len(sys.argv) != 2:
        sys.exit("Uso: python modelo/subir_texto.py texto.txt")
    leer_env()
    token = os.environ.get("HF_TOKEN_ESCRITURA")
    if not token:
        sys.exit("Falta HF_TOKEN_ESCRITURA en el archivo .env")

    archivo = Path(sys.argv[1])
    HfApi(token=token).upload_file(
        path_or_fileobj=str(archivo),
        path_in_repo="entrada/texto.txt",
        repo_id=REPO,
        repo_type="dataset",
        commit_message="Texto nuevo desde el líder",
    )
    print(f"Listo: {archivo} subido a {REPO}/entrada/texto.txt")


if __name__ == "__main__":
    main()
