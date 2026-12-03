const int numBotones = 9;
const int pinesBotones[numBotones] = {2, 3, 4, 5, 6, 7, 8, 9, 10};

const int PIN_RELE = 11;                  // IN del módulo relé (opcional)
const bool SONIDO = true;                 // false = sin clic
const unsigned long CLIC_MS = 40;
const unsigned long SOLTADO_MS = 30;      // antirrebote: tiempo suelto para cerrar el acorde

unsigned int acorde = 0;                  // botones presionados en algún momento
unsigned long inicio = 0;
unsigned long ultimoContacto = 0;

void setup() {
  Serial.begin(9600);
  for (int i = 0; i < numBotones; i++) {
    pinMode(pinesBotones[i], INPUT_PULLUP);
  }
  digitalWrite(PIN_RELE, LOW);
  pinMode(PIN_RELE, OUTPUT);
}

unsigned int leerBotones() {
  unsigned int estado = 0;
  for (int i = 0; i < numBotones; i++) {
    if (digitalRead(pinesBotones[i]) == LOW) estado |= (1u << i);
  }
  return estado;
}

void loop() {
  unsigned int estado = leerBotones();
  unsigned long ahora = millis();

  if (estado) {
    if (!acorde) {
      inicio = ahora;
      if (SONIDO) digitalWrite(PIN_RELE, HIGH);
    }
    acorde |= estado;                     // se acumula hasta soltar todo
    ultimoContacto = ahora;
  } else if (acorde && ahora - ultimoContacto >= SOLTADO_MS) {
    if (ultimoContacto - inicio >= 10) {  // ignora chispazos
      for (int i = 0; i < numBotones; i++) {
        Serial.print((acorde >> i) & 1u ? '1' : '0');
      }
      Serial.println();
    }
    acorde = 0;
  }

  if (ahora - inicio >= CLIC_MS) digitalWrite(PIN_RELE, LOW);
  delay(2);
}
