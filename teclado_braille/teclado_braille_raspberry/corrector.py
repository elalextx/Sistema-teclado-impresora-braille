"""Corrector contextual en español con un Transformer (MLM) sobre ONNX Runtime.

No usa PyTorch ni transformers en la Raspberry Pi.

Cada candidato recibe:  puntaje = contexto (Transformer)
                                  + PESO_FRECUENCIA * frecuencia de la palabra
                                  - costo del error de escritura que habría que suponer
"""
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
from rapidfuzz import process
from rapidfuzz.distance import OSA
from wordfreq import get_frequency_dict

from braille import LETRAS

# Parámetros ajustables (usar medir.py para calibrarlos con frases reales)
PESO_FRECUENCIA = 0.9    # cuánto pesa que una palabra sea común
MARGEN_VALIDA = 2.0      # ventaja necesaria para cambiar una palabra bien escrita
MARGEN_TILDE = 1.0       # entre dos palabras válidas que solo difieren en tilde
MARGEN_DUDOSA = 0.3      # ventaja necesaria si la palabra es rara o desconocida
ZIPF_MINIMO = 2.5        # frecuencia mínima para proponer una palabra
ZIPF_CONOCIDA = 3.0      # desde aquí la palabra escrita se considera válida
MAX_CANDIDATOS = 16
MAX_TOKENS = 4

VOCALES = "aeiouáéíóúü"
PARTES = re.compile(r"^([^\wáéíóúüñ]*)(.*?)([^\wáéíóúüñ]*)$", re.IGNORECASE)


def quitar_tildes(palabra):
    """Elimina tildes y diéresis conservando la ñ."""
    protegida = palabra.replace("ñ", "\x01")
    sin = "".join(c for c in unicodedata.normalize("NFD", protegida)
                  if unicodedata.category(c) != "Mn")
    return sin.replace("\x01", "ñ")


def clave_fonetica(palabra):
    """Iguala las confusiones ortográficas típicas (b/v, s/c/z, ll/y, g/j, h muda)."""
    p = quitar_tildes(palabra).replace("ch", "\x03").replace("h", "").replace("\x03", "ch")
    p = p.replace("ll", "y").replace("v", "b").replace("qu", "k")
    p = re.sub(r"c(?=[ei])", "s", p).replace("z", "s").replace("c", "k")
    return re.sub(r"g(?=[ei])", "j", p)


def _un_punto_de_diferencia(a, b):
    """True si las palabras difieren en una sola celda y esa celda en un solo punto."""
    if len(a) != len(b):
        return False
    distintas = [(x, y) for x, y in zip(a, b) if x != y]
    if len(distintas) != 1:
        return False
    x, y = distintas[0]
    return x in LETRAS and y in LETRAS and len(set(LETRAS[x]) ^ set(LETRAS[y])) == 1


class Lexico:
    """Diccionario con frecuencias (wordfreq) y búsqueda rápida de palabras parecidas."""

    def __init__(self):
        self.zipf = {w: math.log10(f) + 9 for w, f in get_frequency_dict("es", "large").items()
                     if w.isalpha()}
        self.sin_tildes = defaultdict(list)
        self.fonetico = defaultdict(list)
        self.por_largo = defaultdict(list)
        for w, z in self.zipf.items():
            if z >= ZIPF_MINIMO:
                base = quitar_tildes(w)
                if base not in self.sin_tildes:
                    self.por_largo[len(base)].append(base)
                self.sin_tildes[base].append(w)
                self.fonetico[clave_fonetica(w)].append(w)

    def frecuencia(self, w):
        return self.zipf.get(w, 0.0)

    def costo(self, escrita, cand):
        """Qué tan improbable es haber escrito `escrita` queriendo escribir `cand`."""
        if cand == escrita:
            return 0.0
        a, b = quitar_tildes(escrita), quitar_tildes(cand)
        if a == b:
            return 0.4                      # solo tildes
        if clave_fonetica(escrita) == clave_fonetica(cand):
            return 1.5                      # ortografía: ola/hola, baca/vaca
        if a.replace("n", "ñ") == b.replace("n", "ñ"):
            return 1.5                      # n por ñ
        if _un_punto_de_diferencia(escrita, cand) or _un_punto_de_diferencia(a, b):
            return 3.0                      # un punto Braille de más o de menos
        d = OSA.distance(a, b)
        if a + "s" == b or b + "s" == a:
            return 3.0                      # concordancia
        return 4.0 * d

    def candidatos(self, palabra):
        """Candidatos ordenados de más a menos plausible, incluida la palabra escrita."""
        base = quitar_tildes(palabra)
        conocidos = set(self.sin_tildes.get(base, ()))
        conocidos.update(self.fonetico.get(clave_fonetica(palabra), ()))
        for plural in (base + "s", base[:-1] if base.endswith("s") else base + "es"):
            conocidos.update(self.sin_tildes.get(plural, ()))
        if "n" in base:
            for i, c in enumerate(base):
                if c == "n":
                    conocidos.update(self.sin_tildes.get(base[:i] + "ñ" + base[i + 1:], ()))

        # Errores de tipeo: solo si la palabra no es conocida
        if self.frecuencia(palabra) < ZIPF_CONOCIDA and len(base) > 1:
            maximo = 1 if len(base) <= 4 else 2
            for largo in range(len(base) - maximo, len(base) + maximo + 1):
                for forma, _, _ in process.extract(base, self.por_largo.get(largo, []),
                                                   scorer=OSA.distance,
                                                   score_cutoff=maximo, limit=None):
                    conocidos.update(self.sin_tildes[forma])

        conocidos.discard(palabra)
        orden = sorted(conocidos, key=lambda c: (
            -(PESO_FRECUENCIA * self.frecuencia(c) - self.costo(palabra, c)), c))
        return [palabra] + orden[:MAX_CANDIDATOS - 1]


class ModeloONNX:
    """Modelo de lenguaje enmascarado exportado con convertir_modelo.py."""

    def __init__(self, carpeta, archivo=None, hilos=4):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        carpeta = Path(carpeta)
        if archivo is None:
            archivo = "model.int8.onnx" if (carpeta / "model.int8.onnx").exists() else "model.onnx"
        if not (carpeta / archivo).exists():
            raise FileNotFoundError(f"No está {carpeta / archivo}. Ejecuta convertir_modelo.py")

        self.tok = Tokenizer.from_file(str(carpeta / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.no_truncation()
        if self.tok.encode("está", add_special_tokens=False).ids == \
                self.tok.encode("esta", add_special_tokens=False).ids:
            raise ValueError("Este modelo ignora las tildes; elige otro (por ejemplo BETO cased).")
        self.mask_id = self.tok.token_to_id("[MASK]")

        op = ort.SessionOptions()
        op.intra_op_num_threads = hilos
        op.inter_op_num_threads = 1
        op.enable_cpu_mem_arena = False     # menos RAM en la Pi
        self.sesion = ort.InferenceSession(str(carpeta / archivo), op,
                                           providers=["CPUExecutionProvider"])
        self.entradas = {e.name for e in self.sesion.get_inputs()}
        self.nombre = f"{carpeta.name}/{archivo}"

    def ids(self, texto):
        return self.tok.encode(texto, add_special_tokens=False).ids

    def puntuar(self, izquierda, derecha, candidatos):
        """Log-probabilidad media por token de cada candidato entre `izquierda` y `derecha`.

        Se hace una sola inferencia por cada largo distinto (en tokens) y se enmascaran
        tantas posiciones como tokens tenga la palabra, así las palabras partidas en
        varios trozos se puntúan completas.
        """
        grupos = defaultdict(list)
        for c in candidatos:
            ids = self.ids(c)
            if 0 < len(ids) <= MAX_TOKENS:
                grupos[len(ids)].append((c, ids))

        antes = self.tok.encode(izquierda, add_special_tokens=False).ids if izquierda else []
        despues = self.tok.encode(derecha, add_special_tokens=False).ids if derecha else []
        cls, sep = self.tok.token_to_id("[CLS]"), self.tok.token_to_id("[SEP]")
        antes, despues = antes[-80:], despues[:40]

        puntajes = {}
        for n, grupo in grupos.items():
            entrada = [cls] + antes + [self.mask_id] * n + despues + [sep]
            x = np.array([entrada], dtype=np.int64)
            datos = {"input_ids": x, "attention_mask": np.ones_like(x)}
            if "token_type_ids" in self.entradas:
                datos["token_type_ids"] = np.zeros_like(x)
            inicio = 1 + len(antes)
            logits = self.sesion.run(["logits"], datos)[0][0, inicio:inicio + n]
            maximo = logits.max(axis=-1, keepdims=True)
            logp = logits - maximo - np.log(np.exp(logits - maximo).sum(axis=-1, keepdims=True))
            for cand, ids in grupo:
                media = float(np.mean([logp[i, t] for i, t in enumerate(ids)]))
                puntajes[cand] = media - 0.5 * (n - 1)
        return puntajes


def _mayuscula(s):
    return s[:1].upper() + s[1:]


class Corrector:
    def __init__(self, modelo, lexico=None):
        self.modelo = modelo
        self.lexico = lexico or Lexico()

    def _provisional(self, token):
        """Mejor apuesta sin modelo, para que el contexto a la derecha no lleve errores."""
        antes, nucleo, despues = PARTES.match(token).groups()
        p = nucleo.lower()
        if not p.isalpha() or self.lexico.frecuencia(p) >= ZIPF_CONOCIDA:
            return token
        c = self.lexico.candidatos(p)
        return antes + (c[1] if len(c) > 1 else nucleo) + despues

    def sugerir(self, palabras, indice, contexto_previo=""):
        """Devuelve la sugerencia para palabras[indice] (la misma si no hay cambio)."""
        token = palabras[indice]
        antes, nucleo, despues = PARTES.match(token).groups()
        escrita = nucleo.lower()
        if not escrita.isalpha():            # números y signos no se tocan
            return token
        candidatos = self.lexico.candidatos(escrita)
        if len(candidatos) == 1:             # sin alternativas: no se gasta el modelo
            return token

        izquierda = " ".join(palabras[:indice]) + (" " + antes if antes else "")
        derecha = " ".join([despues] + [self._provisional(p) for p in palabras[indice + 1:]]).strip()
        if not derecha.endswith((".", "?", "!")):
            derecha += "."
        inicio_de_frase = not izquierda.strip() or izquierda.rstrip().endswith(".")
        izquierda = _mayuscula(izquierda.strip())
        if contexto_previo:
            izquierda = f"{_mayuscula(contexto_previo.rstrip('. '))}. {izquierda}".strip()
            inicio_de_frase = inicio_de_frase or izquierda.endswith(".")

        formas = {(_mayuscula(c) if inicio_de_frase else c): c for c in candidatos}
        contexto = self.modelo.puntuar(izquierda, derecha, list(formas))
        totales = {
            formas[f]: s + PESO_FRECUENCIA * self.lexico.frecuencia(formas[f])
            - self.lexico.costo(escrita, formas[f])
            for f, s in contexto.items()
        }
        if not totales:
            return token
        mejor = max(totales, key=totales.get)
        if mejor == escrita:
            return token

        # La palabra es dudosa si es rara o si su versión con tilde o ñ es mucho más común
        frecuencia = self.lexico.frecuencia(escrita)
        solo_tilde = quitar_tildes(mejor) == quitar_tildes(escrita)
        solo_marca = quitar_tildes(mejor).replace("ñ", "n") == quitar_tildes(escrita).replace("ñ", "n")
        if frecuencia < ZIPF_CONOCIDA or (solo_marca and self.lexico.frecuencia(mejor) > frecuencia + 0.8):
            margen = MARGEN_DUDOSA
        else:
            margen = MARGEN_TILDE if solo_tilde else MARGEN_VALIDA
        base = totales.get(escrita)
        if base is not None and totales[mejor] - base < margen:
            return token
        if nucleo[:1].isupper():
            mejor = _mayuscula(mejor)
        return antes + mejor + despues
