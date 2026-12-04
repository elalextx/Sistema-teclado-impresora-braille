// Nodo n2: Actuador impresora Braille (relé 5 V en D11 + LED interno D13).
// Protocolo serie (9600 baudios, una línea por mensaje):
//   LATIDO
//   CMD|<id>|<accion>|<ttl_s>   (accion: imprimir | detener)
// Modo seguro: si pasan 60 s sin orden válida ni latido, apaga el actuador.

const int PIN_ACTUADOR = 11;
const unsigned long TIMEOUT_SEGURO_MS = 60000UL;
const unsigned long DURACION_IMPRESION_MS = 5000UL;
const int MAX_IDS = 12;

String idsVistos[MAX_IDS];
int indiceId = 0;

unsigned long tUltimoContacto = 0;
unsigned long tInicioAccion = 0;
bool imprimiendo = false;
bool modoSeguro = false;
String bufferSerie = "";

bool idRepetido(const String &id) {
  for (int i = 0; i < MAX_IDS; i++) {
    if (idsVistos[i] == id) return true;
  }
  return false;
}

void registrarId(const String &id) {
  idsVistos[indiceId] = id;
  indiceId = (indiceId + 1) % MAX_IDS;
}

void emitirEstado(const char *estado, const char *detalle) {
  Serial.print("{\"nodo\":\"n2\",\"actuador\":\"impresora\",\"estado\":\"");
  Serial.print(estado);
  Serial.print("\",\"detalle\":\"");
  Serial.print(detalle);
  Serial.println("\"}");
}

void aplicarSeguro(const char *detalle) {
  digitalWrite(PIN_ACTUADOR, LOW);
  digitalWrite(LED_BUILTIN, LOW);
  imprimiendo = false;
  if (!modoSeguro) {
    modoSeguro = true;
    emitirEstado("seguro", detalle);
  }
}

void procesarLinea(String linea) {
  linea.trim();
  if (linea.length() == 0) return;

  if (linea == "LATIDO") {
    tUltimoContacto = millis();
    if (modoSeguro) {
      modoSeguro = false;
      emitirEstado("libre", "recuperado por latido");
    }
    return;
  }

  // Formato: CMD|<id>|<accion>|<ttl_s>
  if (!linea.startsWith("CMD|")) return;
  int p1 = linea.indexOf('|');
  int p2 = linea.indexOf('|', p1 + 1);
  int p3 = linea.indexOf('|', p2 + 1);
  if (p2 < 0 || p3 < 0) return;

  String id = linea.substring(p1 + 1, p2);
  String accion = linea.substring(p2 + 1, p3);
  long ttl = linea.substring(p3 + 1).toInt();

  // Descartar orden vencida
  if (ttl <= 0) {
    Serial.print("{\"nodo\":\"n2\",\"rechazada\":\"vencida\",\"id\":\"");
    Serial.print(id);
    Serial.println("\"}");
    return;
  }

  // Descartar orden repetida
  if (idRepetido(id)) {
    Serial.print("{\"nodo\":\"n2\",\"rechazada\":\"repetida\",\"id\":\"");
    Serial.print(id);
    Serial.println("\"}");
    return;
  }

  registrarId(id);
  tUltimoContacto = millis();
  modoSeguro = false;

  if (accion == "imprimir") {
    digitalWrite(PIN_ACTUADOR, HIGH);
    digitalWrite(LED_BUILTIN, HIGH);
    imprimiendo = true;
    tInicioAccion = millis();
    emitirEstado("imprimiendo", "orden ejecutada");
  } else if (accion == "detener") {
    digitalWrite(PIN_ACTUADOR, LOW);
    digitalWrite(LED_BUILTIN, LOW);
    imprimiendo = false;
    emitirEstado("detenida", "orden de detencion");
  }
}

void setup() {
  Serial.begin(9600);
  pinMode(PIN_ACTUADOR, OUTPUT);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(PIN_ACTUADOR, LOW);
  digitalWrite(LED_BUILTIN, LOW);
  tUltimoContacto = millis();
  emitirEstado("libre", "inicio");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      procesarLinea(bufferSerie);
      bufferSerie = "";
    } else if (bufferSerie.length() < 120) {
      bufferSerie += c;
    }
  }

  unsigned long ahora = millis();

  if (imprimiendo && (ahora - tInicioAccion >= DURACION_IMPRESION_MS)) {
    digitalWrite(PIN_ACTUADOR, LOW);
    digitalWrite(LED_BUILTIN, LOW);
    imprimiendo = false;
    emitirEstado("libre", "impresion finalizada");
  }

  if (ahora - tUltimoContacto >= TIMEOUT_SEGURO_MS) {
    aplicarSeguro("sin orden ni latido en 60 s");
  }
}
