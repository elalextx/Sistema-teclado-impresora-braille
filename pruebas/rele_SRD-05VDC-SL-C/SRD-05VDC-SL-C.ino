const int PIN_BOTON = 2;      // pulsador a GND
const int PIN_RELE = 9;       // pin S / IN del módulo relé
const int PULSO_MS = 40;      // pulso corto para un solo "clac"

unsigned long cuenta = 0;

void setup() {
  Serial.begin(9600);
  pinMode(PIN_BOTON, INPUT_PULLUP);
  pinMode(PIN_RELE, OUTPUT);
  digitalWrite(PIN_RELE, LOW);
  Serial.println("Listo. Presiona el boton.");
}

void loop() {
  if (digitalRead(PIN_BOTON) == LOW) {
    delay(20);
    if (digitalRead(PIN_BOTON) == LOW) {
      Serial.println("Pulsado");

      digitalWrite(PIN_RELE, HIGH);   // activa el relé
      delay(PULSO_MS);
      digitalWrite(PIN_RELE, LOW);    // lo suelta

      cuenta++;
      Serial.print("Activacion ");
      Serial.println(cuenta);

      while (digitalRead(PIN_BOTON) == LOW) {}
      delay(50);
    }
  }
}
