#include <Stepper.h>
//librería que se usa para el step motor

Stepper motor(2048, 8, 10, 9, 11);
//2048 = una vuelta completa; 8, 10, 9 y 11 son los pines a IN1..IN4

const int CICLOS = 100;
const int PASOS_PUNZON = 128;   // 128 pasos = 22,5° de giro (carrera simulada)
long posicion = 0;              // pasos respecto al origen

void mover(long pasos) {
  motor.step(pasos);
  posicion += pasos;
}

void setup() {
  Serial.begin(9600);
  motor.setSpeed(10);           // RPM; sobre 15-20 el motor empieza a fallar

  // 1) ORIGEN: el motor está suelto, alinea la marca con la referencia
  Serial.println("Alinea la marca con la referencia. Empieza en 5 s...");
  delay(5000);
  posicion = 0;                 // esta posición queda como origen
  Serial.println("Origen fijado. Inicio de la prueba.");

  // 2) 100 ciclos de "perforado"
  for (int i = 1; i <= CICLOS; i++) {
    unsigned long inicio = millis();

    mover(PASOS_PUNZON);        // baja el punzón
    mover(-PASOS_PUNZON);       // vuelve a la posición inicial

    Serial.print("Ciclo ");
    Serial.print(i);
    Serial.print(": ");
    Serial.print(millis() - inicio);
    Serial.println(" ms");

    delay(500);
  }

  // 3) volver al origen y terminar
  mover(-posicion);             // corrige cualquier diferencia contada
  Serial.print("Fin. Posicion final (pasos): ");
  Serial.println(posicion);
  Serial.println("Revisa si la marca quedo alineada con la referencia.");

  // soltar las bobinas para que no se caliente
  for (int pin = 8; pin <= 11; pin++) digitalWrite(pin, LOW);
  delay(500);
}

void loop() {
  // vacío: la prueba corre una sola vez al encender o resetear
}
