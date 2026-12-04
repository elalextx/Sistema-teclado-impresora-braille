# Seguridad y canal SSH entre Raspberry Pi y PC

## Configuración aplicada en la Raspberry Pi (`/etc/ssh/sshd_config.d/99-braille.conf`)
- `PasswordAuthentication no`
- `KbdInteractiveAuthentication no`
- `PermitRootLogin no`
- `PubkeyAuthentication yes`
- `AllowUsers jbarrera04`

## Uso en la arquitectura
1. **Autenticación por clave `ed25519`:** sin contraseña y con huella del host verificada (`known_hosts`).
2. **Transferencia segura de configuración:** copia de `.env` mediante `scp` con verificación de integridad `sha256sum` en origen y destino (ninguna clave ni credencial se sube a Git).
3. **Túnel SSH autoreconectable para el bridge MQTT:** el PC abre una conexión saliente con `autossh -M 0 -N -L 1884:127.0.0.1:1883 rpi-braille`. Ambos brokers Mosquitto escuchan solo en `127.0.0.1:1883`, cumpliendo la regla de no exponer puertos entrantes a la red.
