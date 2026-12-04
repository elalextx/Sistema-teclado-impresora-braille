const int numBotones = 9;
const int pinesBotones[numBotones] = {2, 3, 4, 5, 6, 7, 8, 9, 10};

const int PIN_RELE = 11;     // IN del módulo relé (D2-D10 ya los usan los botones)
const bool SONIDO = true;    // false = sin clic (sirve para comparar pruebas)

void setup() {
  Serial.begin(9600);
  for (int i = 0; i < numBotones; i++) {
    pinMode(pinesBotones[i], INPUT_PULLUP);
  }
  digitalWrite(PIN_RELE, LOW);
  pinMode(PIN_RELE, OUTPUT);
}

void loop() {
  bool algunBoton = false;

  for (int i = 0; i < numBotones; i++) {
    if (digitalRead(pinesBotones[i]) == LOW) {
      algunBoton = true;
      break;
    }
  }

  if (algunBoton) {
    if (SONIDO) digitalWrite(PIN_RELE, HIGH);   // clac al detectar la pulsación
    delay(50); // Antirrebote y ventana del acorde
    if (SONIDO) digitalWrite(PIN_RELE, LOW);

    String estadoBraille = "";
    // Leemos del pin 2 al 10 en orden estricto
    for (int i = 0; i < numBotones; i++) {
      if (digitalRead(pinesBotones[i]) == LOW) {
        estadoBraille += "1";
      } else {
        estadoBraille += "0";
      }
    }

    Serial.println(estadoBraille);

    // Esperar a que se suelten todos los botones
    while (true) {
      bool liberados = true;
      for (int i = 0; i < numBotones; i++) {
        if (digitalRead(pinesBotones[i]) == LOW) {
          liberados = false;
        }
      }
      if (liberados) break;
      delay(20);
    }
    delay(100);
  }
}
