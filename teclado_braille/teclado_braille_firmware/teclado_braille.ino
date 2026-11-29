const int numBotones = 9;
const int pinesBotones[numBotones] = {2, 3, 4, 5, 6, 7, 8, 9, 10};

void setup() {
  Serial.begin(9600);
  for (int i = 0; i < numBotones; i++) {
    pinMode(pinesBotones[i], INPUT_PULLUP);
  }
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
    delay(50); // Antirrebote
    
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
