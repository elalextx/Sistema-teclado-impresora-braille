// Nodo n1: Teclado Braille de 9 pulsadores (sin delay(), máquina de estados con millis())
const int NUM_BOTONES = 9;
const int PINES[NUM_BOTONES] = {2, 3, 4, 5, 6, 7, 8, 9, 10};
const int PIN_RELE = 11;
const bool SONIDO = true;

const unsigned long VENTANA_ACORDE_MS = 50;
const unsigned long REVISION_SOLTAR_MS = 20;
const unsigned long REPOSO_MS = 100;

enum Estado { ESPERANDO, VENTANA_ACORDE, ESPERANDO_SOLTAR, REPOSO };
Estado estado = ESPERANDO;
unsigned long tMarca = 0;

bool algunBotonPresionado() {
  for (int i = 0; i < NUM_BOTONES; i++) {
    if (digitalRead(PINES[i]) == LOW) return true;
  }
  return false;
}

void setup() {
  Serial.begin(9600);
  for (int i = 0; i < NUM_BOTONES; i++) {
    pinMode(PINES[i], INPUT_PULLUP);
  }
  pinMode(PIN_RELE, OUTPUT);
  digitalWrite(PIN_RELE, LOW);
}

void loop() {
  unsigned long ahora = millis();

  switch (estado) {
    case ESPERANDO:
      if (algunBotonPresionado()) {
        if (SONIDO) digitalWrite(PIN_RELE, HIGH);
        tMarca = ahora;
        estado = VENTANA_ACORDE;
      }
      break;

    case VENTANA_ACORDE:
      if (ahora - tMarca >= VENTANA_ACORDE_MS) {
        if (SONIDO) digitalWrite(PIN_RELE, LOW);
        char patron[10];
        bool valido = false;
        for (int i = 0; i < NUM_BOTONES; i++) {
          if (digitalRead(PINES[i]) == LOW) {
            patron[i] = '1';
            valido = true;
          } else {
            patron[i] = '0';
          }
        }
        patron[9] = '\0';
        // Descarta lecturas inválidas (rebote donde todos volvieron a HIGH)
        if (valido) {
          Serial.print("{\"nodo\":\"n1\",\"patron\":\"");
          Serial.print(patron);
          Serial.println("\"}");
        }
        tMarca = ahora;
        estado = ESPERANDO_SOLTAR;
      }
      break;

    case ESPERANDO_SOLTAR:
      if (ahora - tMarca >= REVISION_SOLTAR_MS) {
        tMarca = ahora;
        if (!algunBotonPresionado()) {
          estado = REPOSO;
        }
      }
      break;

    case REPOSO:
      if (ahora - tMarca >= REPOSO_MS) {
        estado = ESPERANDO;
      }
      break;
  }
}
