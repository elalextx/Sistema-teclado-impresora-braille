#!/usr/bin/env python3
"""Teclado Braille: Arduino (9 botones) -> Raspberry Pi -> voz + corrección con Transformer.

  pines 2..7  puntos Braille 1..6
  pin 8       BORRAR
  pin 9       ENTER (revisa la línea palabra por palabra)
  pin 10      ESPACIO (lee la palabra recién escrita)
  punto 6 solo       FINALIZAR: guarda todo en un .txt
  puntos 3-4-5-6     signo de número (a-j = 1..9 y 0, hasta el siguiente espacio)
  punto 2 solo       coma
  punto 3 solo       punto

Con una sugerencia: ENTER acepta, BORRAR mantiene tu palabra, ESPACIO la repite.
"""
import argparse
import glob
import time
from datetime import datetime
from pathlib import Path

import serial

from braille import NOMBRES_SIGNOS, TABLA_BRAILLE, Editor
from corrector import Corrector, ModeloONNX
from voz import Voz

CARPETA = Path(__file__).resolve().parent


def buscar_puerto():
    """Devuelve el primer puerto donde parece estar el Arduino."""
    puertos = sorted(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*"))
    return puertos[0] if puertos else "/dev/ttyUSB0"


def leer_accion(arduino):
    """Espera el próximo acorde válido y devuelve su significado."""
    while True:
        linea = arduino.readline().decode("utf-8", errors="ignore").strip()
        if len(linea) != 9:
            continue
        accion = TABLA_BRAILLE.get(linea)
        if accion is not None:
            return accion
        print(f"Patrón no reconocido: {linea}")


def decidir(arduino, voz, original, sugerida):
    resumen = f"Escribiste: {original}. Sugerencia: {sugerida}."
    ayuda = "Enter para aceptar. Borrar para mantener. Espacio para repetir."
    print(f"  [Escrita]    : {original}\n  [Sugerencia] : {sugerida}")
    arduino.reset_input_buffer()
    voz.decir(f"{resumen} Enter acepta, borrar mantiene.", interrumpir=True)
    while True:
        accion = leer_accion(arduino)
        if accion == "ENTER":
            voz.decir("Aceptada", interrumpir=True)
            return sugerida
        if accion == "BORRAR":
            voz.decir("Se mantiene", interrumpir=True)
            return original
        voz.decir(resumen if accion == "ESPACIO" else ayuda, interrumpir=True)


def revisar_linea(arduino, voz, corrector, linea, anterior=""):
    print(f"\n[Línea escrita]: {linea}")
    if corrector is None:
        voz.decir(linea)
        return linea
    voz.decir("Analizando", interrumpir=True)
    palabras = linea.split()
    cambios = False
    inicio = time.perf_counter()
    espera = 0.0
    for i in range(len(palabras)):
        try:
            sugerida = corrector.sugerir(palabras, i, anterior)
        except Exception as e:                     # un fallo no debe borrar el texto
            print(f"[Error al corregir '{palabras[i]}']: {e}")
            continue
        if sugerida != palabras[i]:
            cambios = True
            t = time.perf_counter()
            palabras[i] = decidir(arduino, voz, palabras[i], sugerida)
            espera += time.perf_counter() - t
    final = " ".join(palabras)
    print(f"[Línea final]: {final}   (análisis: {time.perf_counter() - inicio - espera:.1f} s)\n")
    voz.decir(f"{'Línea final' if cambios else 'Sin correcciones'}: {final}")
    arduino.reset_input_buffer()
    return final


def guardar_texto(lineas):
    ruta = CARPETA / datetime.now().strftime("texto_braille_%Y%m%d_%H%M%S.txt")
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return ruta


def bucle(arduino, voz, corrector):
    editor = Editor()
    lineas = []
    while True:
        accion = leer_accion(arduino)

        if accion == "ESPACIO":
            palabra = editor.espacio()
            if palabra:
                voz.decir(palabra, interrumpir=True)
            print(f"Texto: '{editor.texto}'")

        elif accion in ("ENTER", "FINALIZAR"):
            pendiente = editor.texto.strip()
            editor.limpiar()
            if pendiente:
                lineas.append(revisar_linea(arduino, voz, corrector, pendiente,
                                            lineas[-1] if lineas else ""))
            elif accion == "ENTER":
                voz.decir("Línea vacía", interrumpir=True)
            if accion == "FINALIZAR":
                if not lineas:
                    voz.decir("No hay texto para guardar")
                    continue
                try:
                    ruta = guardar_texto(lineas)
                except OSError as e:
                    print(f"[Error] No se pudo guardar: {e}")
                    voz.decir("No se pudo guardar el archivo")
                    continue
                print(f"[Guardado] {len(lineas)} línea(s) en {ruta}")
                voz.decir(f"Texto guardado. Líneas: {len(lineas)}")
                lineas = []

        elif accion == "BORRAR":
            voz.decir("borrado" if editor.borrar() else "nada que borrar", interrumpir=True)
            print(f"Texto: '{editor.texto}'")

        elif accion == "NUMERO":
            editor.numero()
            voz.decir("número", interrumpir=True)

        else:
            escrito = editor.caracter(accion)
            print(f"'{escrito}' | Texto: '{editor.texto}'")
            voz.decir(NOMBRES_SIGNOS.get(escrito, escrito), interrumpir=True)


def main():
    ap = argparse.ArgumentParser(description="Teclado Braille")
    ap.add_argument("--puerto", help="por defecto se detecta solo")
    ap.add_argument("--modelo", default=str(CARPETA / "modelo"), help="carpeta del modelo ONNX")
    ap.add_argument("--archivo", help="model.onnx o model.int8.onnx")
    args = ap.parse_args()
    args.puerto = args.puerto or buscar_puerto()

    voz = Voz()
    try:
        inicio = time.perf_counter()
        corrector = Corrector(ModeloONNX(args.modelo, args.archivo))
        corrector.sugerir(["hola", "mundo"], 0)    # calentamiento
        print(f"Corrector listo ({corrector.modelo.nombre}) en {time.perf_counter() - inicio:.1f} s")
    except Exception as e:
        corrector = None
        print(f"[Aviso] Sin corrección: {e}")
        voz.decir("Aviso. Sin corrección")

    arduino = None
    try:
        print(f"Conectando al Arduino en {args.puerto}...")
        arduino = serial.Serial(args.puerto, 9600, timeout=1)
        time.sleep(2)                              # el Arduino se reinicia al abrir el puerto
        arduino.reset_input_buffer()
        print("¡Teclado Braille activo!\n")
        voz.decir("Sistema iniciado")
        bucle(arduino, voz, corrector)
    except serial.SerialException as e:
        print(f"Error de puerto serie ({args.puerto}): {e}")
        voz.decir("Error con el teclado")
        voz.esperar()
    except KeyboardInterrupt:
        print("\nPrograma finalizado.")
        voz.decir("Sistema apagado", interrumpir=True)
        voz.esperar()
    finally:
        if arduino is not None and arduino.is_open:
            arduino.close()


if __name__ == "__main__":
    main()
