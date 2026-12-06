#!/usr/bin/env python3
"""Teclado Braille: Arduino (9 botones) -> PC / Raspberry Pi -> voz + corrección ML.

Pines del Arduino (en orden de la cadena de 9 caracteres):
  pin 2..7  -> puntos Braille 1..6
  pin 8     -> BORRAR
  pin 9     -> ENTER (revisa la línea palabra por palabra con el modelo Transformer)
  pin 10    -> ESPACIO (lee la palabra que acabas de escribir)
  pin 7 solo (patrón 000001000, punto 6) -> FINALIZAR: guarda todas las
            líneas escritas en un archivo .txt

Cuando hay una sugerencia en una palabra, el sistema espera tu decisión:
  ENTER   -> aceptar la sugerencia para esa palabra
  BORRAR  -> quedarse con la palabra original (útil para nombres o inglés)
  ESPACIO -> repetir la sugerencia
"""

import difflib
import json
import subprocess
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import serial
from spellchecker import SpellChecker

from mqtt_puente import PuenteMQTT

# En Linux suele ser /dev/ttyUSB0 o /dev/ttyACM0
PUERTO_SERIAL = "/dev/ttyUSB0"
BAUDIOS = 9600

# Modelo Transformer en español (BETO - Masked Language Model)
MODELO_TRANSFORMER = "dccuchile/bert-base-spanish-wwm-cased"


# ---------------------------------------------------------------------------
# Tabla Braille (español, grado 1), construida a partir de los puntos
# ---------------------------------------------------------------------------
def patron(*puntos):
    """Convierte números de punto (1..9) en la cadena de 9 bits que envía el Arduino."""
    bits = ["0"] * 9
    for p in puntos:
        bits[p - 1] = "1"
    return "".join(bits)


LETRAS = {
    "a": (1,),
    "b": (1, 2),
    "c": (1, 4),
    "d": (1, 4, 5),
    "e": (1, 5),
    "f": (1, 2, 4),
    "g": (1, 2, 4, 5),
    "h": (1, 2, 5),
    "i": (2, 4),
    "j": (2, 4, 5),
    "k": (1, 3),
    "l": (1, 2, 3),
    "m": (1, 3, 4),
    "n": (1, 3, 4, 5),
    "o": (1, 3, 5),
    "p": (1, 2, 3, 4),
    "q": (1, 2, 3, 4, 5),
    "r": (1, 2, 3, 5),
    "s": (2, 3, 4),
    "t": (2, 3, 4, 5),
    "u": (1, 3, 6),
    "v": (1, 2, 3, 6),
    "w": (2, 4, 5, 6),
    "x": (1, 3, 4, 6),
    "y": (1, 3, 4, 5, 6),
    "z": (1, 3, 5, 6),
    # Letras propias del español
    "ñ": (1, 2, 4, 5, 6),
    "á": (1, 2, 3, 5, 6),
    "é": (2, 3, 4, 6),
    "í": (3, 4),
    "ó": (3, 4, 6),
    "ú": (2, 3, 4, 5, 6),
    "ü": (1, 2, 5, 6),
}

TABLA_BRAILLE = {patron(*puntos): letra for letra, puntos in LETRAS.items()}

# Botones de control (solo ese botón presionado)
TABLA_BRAILLE[patron(7)] = "BORRAR"     # pin 8
TABLA_BRAILLE[patron(8)] = "ENTER"      # pin 9
TABLA_BRAILLE[patron(9)] = "ESPACIO"    # pin 10
TABLA_BRAILLE[patron(6)] = "FINALIZAR"  # solo el punto 6 (pin 7) = "000001000"


# ---------------------------------------------------------------------------
# Voz
# ---------------------------------------------------------------------------

def extraer_patron(linea):
    """Acepta tanto una cadena de 9 bits como JSON {"nodo":"n1","patron":"..."}."""
    if linea.startswith("{"):
        try:
            datos = json.loads(linea)
            p = str(datos.get("patron", ""))
            return p if len(p) == 9 and set(p) <= {"0", "1"} else ""
        except json.JSONDecodeError:
            return ""
    return linea if len(linea) == 9 and set(linea) <= {"0", "1"} else ""


def hablar(texto):
    """Dice el texto en voz alta con espeak-ng (voz en español)."""
    try:
        subprocess.run(
            ["espeak-ng", "-v", "es", texto],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        print("[Aviso] espeak-ng no está instalado, no se puede hablar.")
    except Exception as e:
        print(f"Error al reproducir audio: {e}")


# ---------------------------------------------------------------------------
# Motor de Machine Learning (Transformer Contextual en Español)
# ---------------------------------------------------------------------------
def quitar_tildes(palabra):
    """Elimina tildes conservando la letra ñ para comparar raíces fonéticas."""
    protegida = palabra.replace("ñ", "\x01").replace("Ñ", "\x02")
    normalizada = unicodedata.normalize("NFD", protegida)
    sin_tildes = "".join(c for c in normalizada if unicodedata.category(c) != "Mn")
    return sin_tildes.replace("\x01", "ñ").replace("\x02", "Ñ")


class CorrectorTransformer:
    """Modelo Transformer (BETO) que evalúa y corrige palabras según su contexto."""

    def __init__(self, nombre_modelo=MODELO_TRANSFORMER):
        import torch
        from transformers import AutoModelForMaskedLM, AutoTokenizer
        self._torch = torch
        print(f"Cargando modelo Transformer '{nombre_modelo}'...")
        self.device = self._torch.device("cuda" if self._torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(nombre_modelo)
        self.model = AutoModelForMaskedLM.from_pretrained(nombre_modelo).to(self.device)
        self.model.eval()

        # Diccionario base para generar candidatos cercanos (evita cambiar "días" por "noches")
        self.spell = SpellChecker(language="es")
        self.indice_sin_tildes = defaultdict(set)
        for w in self.spell.word_frequency.keys():
            self.indice_sin_tildes[quitar_tildes(w.lower())].add(w.lower())

        print("¡Modelo Transformer cargado exitosamente!")

    def generar_candidatos(self, palabra):
        """Genera variantes ortográficas, de tildes, H omitida y concordancia (s/es)."""
        p = palabra.lower().strip()
        base = quitar_tildes(p)
        candidatos = {p}

        # 1. Variantes con tilde de la misma palabra (ej: "dia" -> "día", "amanecio" -> "amaneció")
        candidatos.update(self.indice_sin_tildes.get(base, set()))

        # 2. Variantes con "h" inicial omitida o agregada (ej: "ola" -> "hola", "oy" -> "hoy")
        if base and base[0] in "aeiou":
            candidatos.update(self.indice_sin_tildes.get("h" + base, set()))
        elif base.startswith("h") and len(base) > 1:
            candidatos.update(self.indice_sin_tildes.get(base[1:], set()))

        # 3. Variantes de concordancia singular/plural (ej: "buenos dia" -> "buenos días")
        if not base.endswith("s"):
            candidatos.update(self.indice_sin_tildes.get(base + "s", set()))
            candidatos.update(self.indice_sin_tildes.get(base + "es", set()))
        else:
            candidatos.update(self.indice_sin_tildes.get(base[:-1], set()))

        # 4. Si la palabra tiene un error de tipeo general, buscar candidatos por distancia de edición
        if p not in self.spell or len(candidatos) <= 1:
            cands_ortograficos = self.spell.candidates(p)
            if cands_ortograficos:
                candidatos.update(c.lower() for c in cands_ortograficos)

        return candidatos

    def puntuar_en_contexto(self, palabras, indice, candidatos):
        """Usa la red neuronal Transformer para calcular la probabilidad de cada candidato en la frase."""
        oracion_masked = list(palabras)
        oracion_masked[indice] = self.tokenizer.mask_token

        # Si la oración tiene una sola palabra (ej: "ola"), damos contexto de frase al Transformer
        if len(palabras) == 1:
            texto_contexto = f"¡{self.tokenizer.mask_token}!"
        else:
            texto_contexto = " ".join(oracion_masked)
            if not texto_contexto.endswith("."):
                texto_contexto += "."

        inputs = self.tokenizer(texto_contexto, return_tensors="pt").to(self.device)
        mask_positions = (inputs.input_ids == self.tokenizer.mask_token_id).nonzero(as_tuple=True)[1]
        if len(mask_positions) == 0:
            return palabras[indice]

        mask_idx = mask_positions[0].item()

        with self._torch.no_grad():
            outputs = self.model(**inputs)
            logits = outputs.logits[0, mask_idx]
            log_probs = self._torch.log_softmax(logits, dim=-1)

        original = palabras[indice].lower()
        base_orig = quitar_tildes(original)
        original_en_diccionario = original in self.spell

        mejor_palabra = original
        mejor_puntaje = float("-inf")
        puntajes = {}

        for cand in candidatos:
            ids = self.tokenizer.encode(cand, add_special_tokens=False)
            if not ids:
                continue

            # Puntaje contextual del Transformer (en escala logarítmica)
            score_transformer = log_probs[ids[0]].item()
            if len(ids) > 1:
                # Pequeña penalización si se divide en sub-tokens
                score_transformer -= 1.0

            # Similitud morfológica con lo que escribió el usuario (0.0 a 1.0)
            similitud = difflib.SequenceMatcher(None, base_orig, quitar_tildes(cand)).ratio()

            # Bonificación si solo falta una tilde o una H muda
            bonus_fonetico = 0.0
            if quitar_tildes(cand) == base_orig and cand != original:
                bonus_fonetico = 2.5  # Prioriza poner tildes correctas según contexto
            elif quitar_tildes(cand) == "h" + base_orig:
                bonus_fonetico = 2.0  # Ej: "ola" -> "hola", "oy" -> "hoy"

            puntaje_total = score_transformer + (similitud * 6.0) + bonus_fonetico
            puntajes[cand] = puntaje_total

            if puntaje_total > mejor_puntaje:
                mejor_puntaje = puntaje_total
                mejor_palabra = cand

        # Si la palabra original existe en el diccionario, solo sugerimos cambiarla
        # si el Transformer está claramente seguro de que el candidato encaja mejor en el contexto
        if original_en_diccionario and mejor_palabra != original:
            margen = puntajes[mejor_palabra] - puntajes.get(original, float("-inf"))
            if margen < 1.8:
                return original

        return mejor_palabra


class CorrectorNube:
    """Corrige línea por línea en la nube (LanguageTool) sin cargar IA en la Raspberry Pi.

    Si no hay internet, usa pyspellchecker como respaldo local liviano.
    """

    URL_API = "https://api.languagetool.org/v2/check"

    def __init__(self):
        self.spell = SpellChecker(language="es")
        print("Corrector en la nube activo (Enter -> API LanguageTool; respaldo offline -> pyspellchecker).")

    def sugerir_linea(self, palabras):
        import urllib.parse
        import urllib.request

        texto = " ".join(palabras)
        sugerencias = {}
        spans = []
        pos = 0
        for p in palabras:
            spans.append((pos, pos + len(p)))
            pos += len(p) + 1

        try:
            datos = urllib.parse.urlencode({"text": texto, "language": "es"}).encode("utf-8")
            req = urllib.request.Request(
                self.URL_API,
                data=datos,
                headers={"User-Agent": "SistemaBrailleUNAB/1.0"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                resultado = json.loads(resp.read().decode("utf-8"))

            for m in resultado.get("matches", []):
                if m.get("rule", {}).get("id") == "UPPERCASE_SENTENCE_START":
                    continue
                offset = m.get("offset", -1)
                length = m.get("length", 0)
                repls = m.get("replacements", [])
                if not repls:
                    continue
                for i, (ini, fin) in enumerate(spans):
                    if offset == ini and length == (fin - ini) and i not in sugerencias:
                        orig = palabras[i].lower()
                        for r in repls:
                            cand = r.get("value", "").strip().lower()
                            if cand and cand != orig:
                                sugerencias[i] = cand
                                break
                        break
            print("  [Nube] Línea revisada vía LanguageTool")
            return sugerencias
        except Exception as e:
            print(f"  [Respaldo local] Sin acceso a la nube ({e}); usando pyspellchecker")
            for i, p in enumerate(palabras):
                low = p.lower()
                if low not in self.spell:
                    cand = self.spell.correction(low)
                    if cand and cand.lower() != low:
                        sugerencias[i] = cand.lower()
            return sugerencias


def crear_corrector():
    return CorrectorNube()


# ---------------------------------------------------------------------------
# Interacción con el usuario para aceptar/rechazar sugerencias por palabra
# ---------------------------------------------------------------------------
def decidir_correccion_palabra(arduino, palabra_orig, palabra_sug):
    """Propone la sugerencia para una palabra y espera la decisión con los botones.

    ENTER   -> acepta la sugerencia
    BORRAR  -> conserva la palabra original
    ESPACIO -> repite la sugerencia
    """
    resumen = f"Escribiste: {palabra_orig}. Sugerencia: {palabra_sug}."
    ayuda = "Enter para aceptar. Borrar para mantener. Espacio para repetir."

    print(f"  [Palabra escrita] : {palabra_orig}")
    print(f"  [Sugerencia ML]   : {palabra_sug}")
    print("  Enter = aceptar | Borrar = mantener original | Espacio = repetir")

    hablar(f"{resumen} {ayuda}")
    arduino.reset_input_buffer()

    while True:
        linea = extraer_patron(arduino.readline().decode("utf-8", errors="ignore").strip())
        if not linea:
            continue

        accion = TABLA_BRAILLE.get(linea)
        if accion == "ENTER":
            hablar("Sugerencia aceptada")
            return palabra_sug
        if accion == "BORRAR":
            hablar("Se mantiene tu palabra")
            return palabra_orig
        if accion == "ESPACIO":
            hablar(resumen)
        else:
            hablar(ayuda)
        arduino.reset_input_buffer()


def revisar_linea(arduino, corrector, original):
    """Revisa una fila palabra por palabra usando el contexto del Transformer."""
    original = original.strip()
    print(f"\n[Línea escrita]: {original}")

    if not original or corrector is None:
        return original

    hablar("Analizando texto")
    palabras = original.split()
    hubo_sugerencias = False

    if hasattr(corrector, "sugerir_linea"):
        sugerencias = corrector.sugerir_linea(palabras)
        for i in range(len(palabras)):
            palabra_actual = palabras[i]
            sugerencia = sugerencias.get(i, palabra_actual.lower())
            if sugerencia != palabra_actual.lower():
                hubo_sugerencias = True
                eleccion = decidir_correccion_palabra(arduino, palabra_actual, sugerencia)
                palabras[i] = eleccion
    else:
        for i in range(len(palabras)):
            palabra_actual = palabras[i]
            candidatos = corrector.generar_candidatos(palabra_actual)
            sugerencia = corrector.puntuar_en_contexto(palabras, i, candidatos)

            if sugerencia != palabra_actual.lower():
                hubo_sugerencias = True
                eleccion = decidir_correccion_palabra(arduino, palabra_actual, sugerencia)
                palabras[i] = eleccion

    final = " ".join(palabras)
    if not hubo_sugerencias:
        hablar(f"Sin correcciones. {final}")
    else:
        hablar(f"Línea final: {final}")

    print(f"[Línea final]: {final}\n")
    return final


def guardar_texto(lineas):
    """Guarda las líneas en un .txt junto al script y devuelve la ruta."""
    nombre = datetime.now().strftime("texto_braille_%Y%m%d_%H%M%S.txt")
    ruta = Path(__file__).resolve().parent / nombre
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return ruta


CICLO_NUBE = Path(__file__).resolve().parent.parent / "modelo" / "ciclo_nube.py"


def revisar_en_nube(ruta):
    """Revisa el texto guardado con BETO en la nube (o por reglas si falla).

    Corre en un hilo aparte para no congelar el teclado: tarda cerca de un minuto.
    """
    try:
        r = subprocess.run(
            [sys.executable, str(CICLO_NUBE), str(ruta)],
            capture_output=True, text=True, timeout=720,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"[Error] Revisión en la nube: {e}")
        hablar("No se pudo revisar el texto")
        return
    if "[MODO] nube" in r.stdout:
        print("[Nube] Revisión con BETO lista")
        hablar("Revisión en la nube lista")
    elif "[MODO] local" in r.stdout:
        print("[Local] Sin nube: revisión por reglas lista")
        hablar("Revisión local lista")
    else:
        print(r.stdout, r.stderr)
        hablar("No se pudo revisar el texto")


# ---------------------------------------------------------------------------
# Bucle principal
# ---------------------------------------------------------------------------
def escuchar_teclado_braille():
    corrector = crear_corrector()
    arduino = None
    puente_mqtt = PuenteMQTT("n1")
    puente_mqtt.iniciar()
    pulsaciones = 0
    t_anterior = time.monotonic()

    try:
        print(f"Conectando al Arduino en {PUERTO_SERIAL}...")
        arduino = serial.Serial(PUERTO_SERIAL, BAUDIOS, timeout=1)
        time.sleep(2)  # el Arduino se reinicia al abrir el puerto
        print("¡Teclado Braille activo!\n")
        hablar("Sistema iniciado")

        texto = ""           # línea completa que se está escribiendo
        palabra = ""         # palabra en curso
        lineas_finales = []  # líneas ya decididas (aceptadas o conservadas)

        while True:
            linea = extraer_patron(arduino.readline().decode("utf-8", errors="ignore").strip())
            if not linea:
                continue

            accion = TABLA_BRAILLE.get(linea)
            if accion is None:
                print(f"Patrón no reconocido: {linea}")
                continue

            ahora = time.monotonic()
            pulsaciones += 1
            intervalo_ms = int((ahora - t_anterior) * 1000)
            t_anterior = ahora

            def enviar_estado(tecla_txt, texto_mostrar, palabra_mostrar, incluir_intervalo=True):
                payload = {
                    "pulsaciones_total": pulsaciones,
                    "caracteres_linea": len(texto_mostrar),
                    "patron": linea[:16],
                    "tecla": tecla_txt[:32],
                    "palabra": palabra_mostrar[-200:],
                    "texto_actual": texto_mostrar[-1000:],
                }
                if incluir_intervalo:
                    payload["intervalo_ms"] = intervalo_ms
                puente_mqtt.publicar_telemetria(payload)

            if accion == "ESPACIO":
                palabra_hablar = palabra
                if palabra:
                    print(f"[Palabra]: {palabra}")
                    palabra = ""
                if texto and not texto.endswith(" "):
                    texto += " "
                print(f"Texto actual: '{texto}'")
                enviar_estado("ESPACIO", texto, palabra)
                if palabra_hablar:
                    hablar(palabra_hablar)

            elif accion == "ENTER":
                original = texto.strip()
                palabra = ""
                enviar_estado("ENTER", original, "")
                if original:
                    final = revisar_linea(arduino, corrector, original)
                    lineas_finales.append(final)
                    enviar_estado("CONFIRMADA", final, "", incluir_intervalo=False)
                else:
                    hablar("Línea vacía")
                texto = ""

            elif accion == "FINALIZAR":
                pendiente = texto.strip()
                palabra = ""
                texto = ""
                enviar_estado("FINALIZAR", pendiente or " | ".join(lineas_finales), "")
                # Si quedó una línea sin cerrar con Enter, también se revisa y se incluye
                if pendiente:
                    lineas_finales.append(revisar_linea(arduino, corrector, pendiente))

                if not lineas_finales:
                    hablar("No hay texto para guardar")
                else:
                    try:
                        resumen_guardado = " | ".join(lineas_finales)
                        ruta = guardar_texto(lineas_finales)
                        n = len(lineas_finales)
                        print(f"[Guardado] {n} línea(s) en {ruta}")
                        enviar_estado("GUARDADO", resumen_guardado, "", incluir_intervalo=False)
                        hablar(f"Texto guardado. {n} línea" + ("" if n == 1 else "s"))
                        threading.Thread(target=revisar_en_nube, args=(ruta,), daemon=True).start()
                        lineas_finales = []  # el siguiente texto empieza de cero
                    except OSError as e:
                        print(f"[Error] No se pudo guardar el archivo: {e}")
                        hablar("No se pudo guardar el archivo")

            elif accion == "BORRAR":
                habia_texto = bool(texto)
                if habia_texto:
                    texto = texto[:-1]
                    palabra = texto.split(" ")[-1]  # recupera la palabra en curso
                    print(f"[Borrado] Texto actual: '{texto}'")
                enviar_estado("BORRAR", texto, palabra)
                hablar("borrado" if habia_texto else "nada que borrar")

            else:  # letra normal
                texto += accion
                palabra += accion
                print(f"Patrón {linea} -> '{accion}' | Texto actual: '{texto}'")
                enviar_estado(accion, texto, palabra)
                hablar(accion)

    except serial.SerialException as e:
        print(f"Error de puerto serial ({PUERTO_SERIAL}): {e}")
        print("Revisa el puerto, los permisos (grupos dialout/uucp) y que el Monitor Serie esté cerrado.")
    except KeyboardInterrupt:
        print("\nPrograma finalizado por el usuario.")
        hablar("Sistema apagado")
    finally:
        puente_mqtt.detener()
        if arduino is not None and arduino.is_open:
            arduino.close()


if __name__ == "__main__":
    escuchar_teclado_braille()