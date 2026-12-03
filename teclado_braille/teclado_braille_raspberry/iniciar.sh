#!/usr/bin/env bash
# Enciende el teclado Braille:  bash iniciar.sh
cd "$(dirname "$(readlink -f "$0")")"
if [ ! -x venv/bin/python ] || [ ! -f modelo/model.int8.onnx ]; then
  echo "Falta instalar. Ejecuta primero:  bash instalar.sh"; exit 1
fi
exec venv/bin/python teclado_braille.py "$@"
