#!/usr/bin/env python3
"""Descarga un modelo en español y lo convierte a ONNX (normal e INT8).

Se ejecuta UNA vez, de preferencia en un PC (en una Pi 3 con 1 GB probablemente falte RAM).
Luego se copia la carpeta generada a la Raspberry Pi.
"""
import argparse
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForMaskedLM, AutoTokenizer

MODELOS = {
    "beto": "dccuchile/bert-base-spanish-wwm-cased",
    "albeto-tiny": "dccuchile/albert-tiny-spanish",
    "albeto-base": "dccuchile/albert-base-spanish",
    "distilbeto": "dccuchile/distilbert-base-spanish-uncased",
}


class SoloLogits(torch.nn.Module):
    def __init__(self, modelo):
        super().__init__()
        self.modelo = modelo

    def forward(self, input_ids, attention_mask):
        return self.modelo(input_ids=input_ids, attention_mask=attention_mask).logits


def convertir(nombre, salida):
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(nombre, use_fast=True)
    if not tok.is_fast:
        raise SystemExit("Este modelo no tiene tokenizador rápido; no sirve para el programa.")
    if tok.encode("está", add_special_tokens=False) == tok.encode("esta", add_special_tokens=False):
        raise SystemExit("Este modelo ignora las tildes: no sirve para corregirlas.")
    modelo, info = AutoModelForMaskedLM.from_pretrained(
        nombre, output_loading_info=True, attn_implementation="eager")
    cabeza = [k for k in info["missing_keys"]
              if k.startswith(("cls.", "predictions.", "vocab_")) and "decoder" not in k]
    if cabeza:
        raise SystemExit(f"El modelo no trae la capa de predicción de palabras: {cabeza}")
    modelo.eval()
    tok.backend_tokenizer.save(str(salida / "tokenizer.json"))

    ejemplo = tok("Hola mundo.", return_tensors="pt")
    ejes = {0: "lote", 1: "largo"}
    opciones = dict(input_names=["input_ids", "attention_mask"], output_names=["logits"],
                    dynamic_axes={"input_ids": ejes, "attention_mask": ejes, "logits": ejes},
                    opset_version=17)
    if "dynamo" in torch.onnx.export.__code__.co_varnames:
        opciones["dynamo"] = False
    with torch.no_grad():
        torch.onnx.export(SoloLogits(modelo), (ejemplo["input_ids"], ejemplo["attention_mask"]),
                          str(salida / "model.onnx"), **opciones)
    quantize_dynamic(salida / "model.onnx", salida / "model.int8.onnx",
                     weight_type=QuantType.QInt8, per_channel=False)
    for f in sorted(salida.iterdir()):
        print(f"  {f.name}: {f.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("modelo", nargs="?", default="beto",
                    help=f"{', '.join(MODELOS)} o un nombre de Hugging Face")
    ap.add_argument("--salida", default="modelo")
    a = ap.parse_args()
    convertir(MODELOS.get(a.modelo, a.modelo), a.salida)
