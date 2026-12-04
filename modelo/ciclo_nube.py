#!/usr/bin/env python3
"""Ciclo completo: sube el texto, corre BETO en la nube, baja y valida el resultado.

Guarda el texto corregido en <nombre>_corregido.txt, junto al original.
Si la nube falla o tarda demasiado, corrige con el corrector local
por reglas: el sistema sigue funcionando sin internet.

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


def ciclo_nube(texto, salida):
    """Devuelve True si la nube corrigió y el resultado se validó."""
    try:
        print("[NUBE] Subiendo texto...")
        if ejecutar([PY, "modelo/subir_texto.py", str(texto)], 60).returncode != 0:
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
        cmd = [PY, "modelo/bajar_resultado.py", str(texto), "--salida", str(salida)]
        return ejecutar(cmd, 120).returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return False


def corregir_local(texto, salida):
    """Respaldo: solo arregla tildes y la h inicial, sin tocar palabras válidas."""
    sys.path.insert(0, str(RAIZ / "modelo"))
    from corrector_local import corregir_linea

    print("[LOCAL] Modo reglas: corrector local sin nube")
    corregidas = []
    for linea in Path(texto).read_text(encoding="utf-8").splitlines():
        if linea.strip():
            c = corregir_linea(linea)
            print(f"  {linea}  ->  {c}")
            corregidas.append(c)
    Path(salida).write_text("\n".join(corregidas) + "\n", encoding="utf-8")
    print(f"[OK] Texto corregido guardado en {salida}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("Uso: python modelo/ciclo_nube.py texto.txt [--sin-nube]")
    texto = Path(args[0]).resolve()
    salida = texto.with_name(texto.stem + "_corregido.txt")

    if "--sin-nube" not in sys.argv and ciclo_nube(texto, salida):
        print("[MODO] nube")
        return
    if "--sin-nube" not in sys.argv:
        print("[AVISO] La nube no respondió o el resultado no es válido")
    corregir_local(texto, salida)
    print("[MODO] local")


if __name__ == "__main__":
    main()
