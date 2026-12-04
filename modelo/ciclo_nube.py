#!/usr/bin/env python3
"""Ciclo completo: sube el texto, corre BETO en la nube, baja y valida el resultado.

Si la nube falla o tarda demasiado, corrige con un corrector local
(pyspellchecker): el sistema sigue funcionando sin internet.

Uso: python modelo/ciclo_nube.py texto.txt [--sin-nube]
  --sin-nube  fuerza el modo local, para probar el respaldo.
"""
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PY = sys.executable
ESPERA_MAX_S = 300


def ejecutar(cmd, timeout):
    return subprocess.run(cmd, cwd=RAIZ, timeout=timeout, text=True)


def ciclo_nube(texto):
    """Devuelve True si la nube corrigió y el resultado se validó."""
    try:
        print("[NUBE] Subiendo texto...")
        if ejecutar([PY, "modelo/subir_texto.py", texto], 60).returncode != 0:
            return False

        print("[NUBE] Disparando el workflow...")
        if ejecutar(["gh", "workflow", "run", "beto.yml"], 60).returncode != 0:
            return False

        subprocess.run(["sleep", "5"])
        listado = subprocess.run(
            ["gh", "run", "list", "--workflow", "beto.yml", "--limit", "1",
             "--json", "databaseId", "-q", ".[0].databaseId"],
            cwd=RAIZ, capture_output=True, text=True, timeout=60,
        )
        run_id = listado.stdout.strip()
        if listado.returncode != 0 or not run_id:
            return False

        print(f"[NUBE] Esperando a GitHub Actions (hasta {ESPERA_MAX_S} s)...")
        espera = subprocess.run(
            ["gh", "run", "watch", run_id, "--exit-status"],
            cwd=RAIZ, capture_output=True, text=True, timeout=ESPERA_MAX_S,
        )
        if espera.returncode != 0:
            return False

        print("[NUBE] Bajando y validando el resultado...")
        return ejecutar([PY, "modelo/bajar_resultado.py", texto], 120).returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return False


def corregir_local(texto):
    """Respaldo: corrección ortográfica simple, sin internet."""
    from spellchecker import SpellChecker

    spell = SpellChecker(language="es")
    print("[LOCAL] Modo reglas: corrector local sin nube")
    for linea in Path(texto).read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        corregidas = [spell.correction(p) or p for p in linea.split()]
        print(f"  {linea}  ->  {' '.join(corregidas)}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("Uso: python modelo/ciclo_nube.py texto.txt [--sin-nube]")
    texto = args[0]

    if "--sin-nube" in sys.argv or not ciclo_nube(texto):
        if "--sin-nube" not in sys.argv:
            print("[AVISO] La nube no respondió o el resultado no es válido")
        corregir_local(texto)


if __name__ == "__main__":
    main()
