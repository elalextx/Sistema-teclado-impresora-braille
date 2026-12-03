#!/usr/bin/env bash
# Instala todo en la Raspberry Pi. Se ejecuta una sola vez, con internet:  bash instalar.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
SWAP=/var/swap-braille

if [ "$(uname -m)" != "aarch64" ]; then
  echo "ERROR: se necesita Raspberry Pi OS de 64 bits."; exit 1
fi
if [ "$(df --output=avail -k . | tail -1)" -lt 7000000 ]; then
  echo "ERROR: se necesitan unos 7 GB libres en la tarjeta microSD."; exit 1
fi

limpiar() {
  if [ -f "$SWAP" ]; then sudo swapoff "$SWAP" 2>/dev/null || true; sudo rm -f "$SWAP"; fi
  rm -rf venv-convertir temporal modelo-parcial
}
trap limpiar EXIT

echo "== 1/4 Paquetes del sistema"
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip espeak-ng

echo "== 2/4 Librerías del teclado"
mkdir -p temporal
export TMPDIR="$PWD/temporal"
python3 -m venv venv
venv/bin/pip install --no-cache-dir -r requirements.txt

if [ ! -f modelo/model.int8.onnx ]; then
  echo "== 3/4 Preparando el modelo (puede tardar bastante, no apagues la Pi)"
  sudo fallocate -l 3G "$SWAP"
  sudo chmod 600 "$SWAP"
  sudo mkswap "$SWAP" >/dev/null
  sudo swapon "$SWAP"
  python3 -m venv venv-convertir
  venv-convertir/bin/pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
  venv-convertir/bin/pip install --no-cache-dir -r requirements-convertir.txt
  HF_HOME="$PWD/temporal/hf" venv-convertir/bin/python convertir_modelo.py beto --salida modelo-parcial
  rm -f modelo-parcial/model.onnx modelo-parcial/model.onnx.data
  rm -rf modelo
  mv modelo-parcial modelo
else
  echo "== 3/4 El modelo ya está preparado"
fi

echo "== 4/4 Permisos del puerto serie"
sudo usermod -aG dialout "$USER"

echo
echo "LISTO. Reinicia la Raspberry Pi (sudo reboot) y luego ejecuta:  bash iniciar.sh"
