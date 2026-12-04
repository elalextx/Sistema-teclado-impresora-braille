#!/usr/bin/env python3
"""Revisa un texto con BETO y guarda las sugerencias en un JSON.

Uso: python modelo/corregir_beto.py entrada.txt resultado.json
Es el mismo corrector del teclado, pero sin Arduino ni voz,
para poder correr en GitHub Actions (la nube).
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "puente"))
from teclado_braille import MODELO_TRANSFORMER, CorrectorTransformer


def revisar_linea(corrector, linea):
    palabras = linea.split()
    corregidas = list(palabras)
    sugerencias = []
    for i, palabra in enumerate(palabras):
        candidatos = corrector.generar_candidatos(palabra)
        sug = corrector.puntuar_en_contexto(palabras, i, candidatos)
        if sug != palabra.lower():
            sugerencias.append({"posicion": i, "original": palabra, "sugerencia": sug})
            corregidas[i] = sug
    return {"original": linea, "corregida": " ".join(corregidas), "sugerencias": sugerencias}


def main():
    if len(sys.argv) != 3:
        sys.exit("Uso: python corregir_beto.py entrada.txt resultado.json")
    entrada, salida = Path(sys.argv[1]), Path(sys.argv[2])
    contenido = entrada.read_text(encoding="utf-8")
    lineas = [l.strip() for l in contenido.splitlines() if l.strip()]

    corrector = CorrectorTransformer()
    resultado = {
        "version": 1,
        "modelo": MODELO_TRANSFORMER,
        "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256_entrada": hashlib.sha256(contenido.encode("utf-8")).hexdigest(),
        "lineas": [revisar_linea(corrector, l) for l in lineas],
    }
    salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Listo: {len(lineas)} línea(s) revisadas -> {salida}")


if __name__ == "__main__":
    main()
