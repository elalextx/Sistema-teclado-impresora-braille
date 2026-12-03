"""Tabla Braille (español, grado 1) y editor de texto: letras, tildes, números y signos.

No depende del hardware ni del modelo, así que se puede probar por separado.
"""


def patron(*puntos):
    """Convierte números de punto (1..9) en la cadena de 9 bits que envía el Arduino."""
    bits = ["0"] * 9
    for p in puntos:
        bits[p - 1] = "1"
    return "".join(bits)


LETRAS = {
    "a": (1,), "b": (1, 2), "c": (1, 4), "d": (1, 4, 5), "e": (1, 5),
    "f": (1, 2, 4), "g": (1, 2, 4, 5), "h": (1, 2, 5), "i": (2, 4),
    "j": (2, 4, 5), "k": (1, 3), "l": (1, 2, 3), "m": (1, 3, 4),
    "n": (1, 3, 4, 5), "o": (1, 3, 5), "p": (1, 2, 3, 4),
    "q": (1, 2, 3, 4, 5), "r": (1, 2, 3, 5), "s": (2, 3, 4),
    "t": (2, 3, 4, 5), "u": (1, 3, 6), "v": (1, 2, 3, 6),
    "w": (2, 4, 5, 6), "x": (1, 3, 4, 6), "y": (1, 3, 4, 5, 6),
    "z": (1, 3, 5, 6),
    "ñ": (1, 2, 4, 5, 6), "á": (1, 2, 3, 5, 6), "é": (2, 3, 4, 6),
    "í": (3, 4), "ó": (3, 4, 6), "ú": (2, 3, 4, 5, 6), "ü": (1, 2, 5, 6),
}

SIGNOS = {",": (2,), ".": (3,)}

# Después del signo de número, las letras a-j valen 1-9 y 0
DIGITOS = dict(zip("abcdefghij", "1234567890"))

TABLA_BRAILLE = {patron(*p): c for c, p in {**LETRAS, **SIGNOS}.items()}
TABLA_BRAILLE[patron(3, 4, 5, 6)] = "NUMERO"
TABLA_BRAILLE[patron(7)] = "BORRAR"      # pin 8
TABLA_BRAILLE[patron(8)] = "ENTER"       # pin 9
TABLA_BRAILLE[patron(9)] = "ESPACIO"     # pin 10
TABLA_BRAILLE[patron(6)] = "FINALIZAR"   # solo el punto 6 (pin 7)

NOMBRES_SIGNOS = {",": "coma", ".": "punto"}


class Editor:
    """Mantiene la línea que se está escribiendo y el modo numérico."""

    def __init__(self):
        self.texto = ""
        self.modo_numero = False

    @property
    def palabra(self):
        return self.texto.split(" ")[-1]

    def limpiar(self):
        self.texto = ""
        self.modo_numero = False

    def numero(self):
        self.modo_numero = True

    def caracter(self, c):
        """Agrega una letra o signo y devuelve lo que realmente se escribió."""
        if self.modo_numero:
            if c in DIGITOS:
                c = DIGITOS[c]
            elif c not in SIGNOS:  # una letra fuera de a-j termina el número
                self.modo_numero = False
        self.texto += c
        return c

    def espacio(self):
        """Cierra la palabra en curso y la devuelve (puede ser vacía)."""
        palabra = self.palabra
        self.modo_numero = False
        if self.texto and not self.texto.endswith(" "):
            self.texto += " "
        return palabra

    def borrar(self):
        """Borra lo último. Devuelve False si no había nada."""
        if self.modo_numero and not self._termina_en_numero():
            self.modo_numero = False  # se cancela el signo de número
            return True
        if not self.texto:
            return False
        self.texto = self.texto[:-1]
        self.modo_numero = self._termina_en_numero()
        return True

    def _termina_en_numero(self):
        p = self.palabra.rstrip(",.")
        return bool(p) and p[-1].isdigit()
