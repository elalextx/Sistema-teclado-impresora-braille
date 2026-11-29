# Sistema teclado-impresora Braille

Teclado Perkins digital de nueve pulsadores e impresora Braille de bajo costo, coordinados por una Raspberry Pi. Es el proyecto del seminario Integrador II (Ingeniería Civil Informática, Universidad Andrés Bello).

Este repositorio tiene el teclado completo (firmware y software de la Raspberry Pi) y las pruebas sueltas del motor paso a paso y del relé que se usa como clic de tecla. El software de impresión todavía no está acá.

## Cómo funciona

Un Arduino UNO lee los nueve pulsadores (seis puntos Braille, borrar, enter y espacio) y manda por USB una cadena de nueve caracteres, uno por pulsador. Un programa en Python en la Raspberry Pi traduce cada cadena a una letra y la dice en voz alta con eSpeak NG. Al presionar Enter, revisa la línea con el modelo BETO y propone correcciones, que el estudiante acepta o rechaza con los mismos botones. Al finalizar, el texto queda guardado en un archivo .txt.

## Estructura del repositorio

```
.
├── teclado_braille/
│   ├── teclado_braille_firmware/
│   │   ├── teclado_braille/teclado_braille.ino            firmware del Arduino
│   │   └── teclado_braille_rele/teclado_braille_rele.ino  lo mismo, con clic de relé en D11
│   └── teclado_braille_raspberry/
│       ├── teclado_braille.py
│       └── requirements.txt
└── pruebas/
    ├── motor_28byj/motor_28byj.ino                        motor 28BYJ-48 con driver ULN2003
    └── SRD-05VDC-SL-C/SRD-05VDC-SL-C.ino                  relé con pulsador
```

Cada `.ino` está dentro de una carpeta con su mismo nombre porque el Arduino IDE lo exige.

## Qué necesitas

- Raspberry Pi 3 Modelo B con fuente de 5 V / 2,5 A y tarjeta microSD.
- Raspberry Pi OS de 64 bits.
- Arduino UNO con su cable USB y el teclado armado (pulsadores en los pines D2 a D10).
- Parlante o audífonos en la salida de audio de la Pi.
- Conexión a internet durante la instalación y la primera ejecución.
- Un computador con el Arduino IDE para cargar el firmware.

## Instalación en la Raspberry Pi

### 1. Revisar que el sistema sea de 64 bits

```bash
uname -m
```

Tiene que responder `aarch64`. Si responde `armv7l`, el sistema es de 32 bits y `pip` normalmente no encuentra una versión de `torch` para instalar. En ese caso hay que reinstalar la Pi con la versión de 64 bits.

### 2. Instalar los paquetes del sistema

```bash
sudo apt update
sudo apt install -y git python3-venv python3-pip espeak-ng
```

`espeak-ng` no se instala con `pip`, por eso va acá. Sin él, el programa funciona pero no habla.

### 3. Clonar el repositorio

```bash
git clone https://github.com/elalextx/Sistema-teclado-impresora-braille.git
cd Sistema-teclado-impresora-braille/teclado_braille/teclado_braille_raspberry
```

Mientras el repositorio sea privado, GitHub te va a pedir un usuario y un token de acceso personal en lugar de la contraseña.

### 4. Crear el entorno virtual e instalar las librerías

```bash
python3 -m venv venv
source venv/bin/activate
pip install --no-cache-dir -r requirements.txt
```

La instalación de `torch` y `transformers` es larga en la Pi 3. Si `pip` termina con `Killed`, se acabó la memoria: cierra otros programas y repite el comando. Si sigue pasando, aumenta el archivo de swap.

### 5. Cargar el firmware al Arduino

Esto se hace desde un computador con el Arduino IDE, no desde la Pi.

1. Abre `teclado_braille.ino` (o `teclado_braille_rele.ino`).
2. Elige la placa Arduino Uno y el puerto del Arduino.
3. Presiona Subir.

La versión con relé necesita un módulo conectado así: `IN` al pin 11, `VCC` a 5V y `GND` a GND. El código supone que el módulo se activa con nivel alto. Con `SONIDO = false` al inicio del archivo se apaga el clic sin cambiar nada más.

Después conecta el Arduino a un puerto USB de la Pi.

### 6. Encontrar el puerto serie

```bash
ls /dev/ttyUSB* /dev/ttyACM*
```

Un Arduino UNO original suele aparecer como `/dev/ttyACM0`, y las copias con chip CH340 como `/dev/ttyUSB0`. El programa usa `/dev/ttyUSB0`, así que si el tuyo es otro, cambia esta línea al inicio de `teclado_braille.py`:

```python
PUERTO_SERIAL = "/dev/ttyACM0"
```

Si al ejecutar sale `Permission denied`, tu usuario no está en el grupo `dialout`. En Raspberry Pi OS el usuario principal normalmente ya está; lo confirmas con `groups`. Si falta:

```bash
sudo usermod -aG dialout $USER
```

y cierra sesión (o reinicia) para que se aplique.

### 7. Probar la voz

```bash
espeak-ng -v es "hola"
```

Si no se escucha nada, revisa la salida de audio en `sudo raspi-config` (System Options, Audio) y el volumen con `alsamixer`.

### 8. Ejecutar

```bash
source venv/bin/activate
python3 teclado_braille.py
```

La primera vez, el programa descarga el modelo BETO desde Hugging Face, y eso necesita internet y puede demorar. Después queda guardado en la caché y ya no hace falta conexión.

La Pi 3 tiene 1 GB de RAM y el modelo ocupa unos 440 MB, así que puede no alcanzar. Si el modelo no carga, el programa avisa y sigue funcionando sin corrección. El informe del proyecto (sección 12) describe las alternativas.

Cuando aparezca "Teclado Braille activo", ya puedes escribir.

## Cómo se usa

Los pulsadores, por pin del Arduino:

- Pines 2 a 7: puntos 1 a 6 del Braille.
- Pin 8: borrar.
- Pin 9: enter. Revisa la línea palabra por palabra.
- Pin 10: espacio. Lee en voz alta la palabra que acabas de escribir.
- Punto 6 solo (pin 7): finalizar. Guarda todo lo escrito.

Cuando el programa propone una corrección, Enter la acepta, Borrar deja la palabra como la escribiste y Espacio repite la sugerencia.

Los textos se guardan junto al script, con nombres como `texto_braille_20261128_153000.txt`. Contienen lo que escribió el estudiante, así que no se suben al repositorio (el `.gitignore` los excluye). Bórralos al terminar la sesión.

## Problemas frecuentes

`could not open port /dev/ttyUSB0`: el puerto es otro (revisa el paso 6) o el Monitor Serie del Arduino IDE está abierto y ocupa el puerto.

`No se pudo cargar el modelo Transformer`: no hay internet en la primera ejecución, o falta memoria. El teclado sigue funcionando sin corrección.

`Patrón no reconocido`: se presionó una combinación de botones que no está en la tabla Braille. El firmware actual toma el acorde en una ventana de 50 ms, así que conviene presionar los puntos casi a la vez.

`Killed` durante `pip install`: ver el paso 4.
