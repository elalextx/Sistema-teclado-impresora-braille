"""Corrector local por reglas (sin internet ni BETO).

Solo toca palabras que no están en el diccionario y solo arregla dos
errores típicos del teclado Braille: tilde faltante y h inicial omitida.
Las palabras válidas, nombres y palabras raras se dejan igual.
"""
import unicodedata
from collections import defaultdict

from spellchecker import SpellChecker

_spell = SpellChecker(language="es")
_indice = defaultdict(set)


def _sin_tildes(palabra):
    protegida = palabra.replace("ñ", "\x01")
    normalizada = unicodedata.normalize("NFD", protegida)
    limpia = "".join(c for c in normalizada if unicodedata.category(c) != "Mn")
    return limpia.replace("\x01", "ñ")


for _w in _spell.word_frequency.keys():
    _indice[_sin_tildes(_w.lower())].add(_w.lower())


def corregir_palabra(palabra):
    p = palabra.lower()
    if p in _spell:
        return palabra
    base = _sin_tildes(p)
    candidatos = set(_indice.get(base, set()))
    if base and base[0] in "aeiou":
        candidatos |= _indice.get("h" + base, set())
    candidatos.discard(p)
    if not candidatos:
        return palabra
    return max(candidatos, key=lambda c: _spell.word_frequency[c])


def corregir_linea(linea):
    return " ".join(corregir_palabra(p) for p in linea.split())
