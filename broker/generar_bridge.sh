#!/usr/bin/env bash
# Genera broker/mosquitto_bridge.conf leyendo MQTT_PASS_BRIDGE desde .env.
# El archivo generado está en .gitignore para no exponer contraseñas.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
set -a; source "$RAIZ/.env"; set +a

HOST_REMOTO="${1:-127.0.0.1}"
PUERTO_REMOTO="${2:-1884}"
EQUIPO="${MQTT_EQUIPO:-eq05}"

cat > "$RAIZ/broker/mosquitto_bridge.conf" << CONF
listener 1883 127.0.0.1
allow_anonymous false
password_file broker/passwd
acl_file broker/acl
persistence true
persistence_location broker/data/

connection puente-rpi
address ${HOST_REMOTO}:${PUERTO_REMOTO}
remote_username bridge
remote_password ${MQTT_PASS_BRIDGE}
topic micro/${EQUIPO}/# both 1
cleansession false
try_private false
restart_timeout 5
CONF

chmod 600 "$RAIZ/broker/mosquitto_bridge.conf"
echo "Generado broker/mosquitto_bridge.conf -> ${HOST_REMOTO}:${PUERTO_REMOTO}"
