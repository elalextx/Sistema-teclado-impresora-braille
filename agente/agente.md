# Agente · Teclado e Impresora Braille (eq05)

## Proyecto
Teclado Braille de 9 pulsadores (Arduino n1 + Raspberry Pi) con corrección contextual en la nube (BETO) e impresora Braille de baja tensión (Arduino n2 + PC).

## Regla de decisión (sin LLM)
1. Si existe un texto corregido y validado que aún no fue impreso, propone la acción `imprimir` sobre el archivo más antiguo pendiente.
2. Si no hay texto pendiente, decide `esperar`.
3. Respeta los guardarraíles de `politicas.json`: máximo 6 impresiones por hora y mínimo 2 minutos entre una impresión y la siguiente.
4. Nunca modifica firmware ni umbrales de los nodos; toda orden lleva `id`, `origen` y `expira` (60 s), y es revalidada antes de publicarse por MQTT.
5. Si existe una orden manual vigente (10 minutos), el líder bloquea la acción automática del agente.
