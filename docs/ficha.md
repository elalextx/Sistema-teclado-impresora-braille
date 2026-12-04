# Ficha del proyecto

| Campo | Respuesta |
|---|---|
| **Proyecto** | Teclado Braille de 9 pulsadores que permite escribir y corregir texto con voz, y una impresora Braille que perfora papel a partir de ese texto. Ayuda a una persona a escribir y revisar un documento en Braille sin depender de otra. |
| **Sensores** | n1 (Arduino + Raspberry): 9 pulsadores del teclado; cada pulsación genera un patrón de 9 bits. n2 (Arduino + PC): sin sensor propio, reporta su estado (libre/ocupada, celdas perforadas). |
| **Variable crítica** | Texto pendiente de imprimir. No hay predicción numérica: el modelo (BETO) corrige el texto en la nube antes de imprimir (acordado con el profesor). |
| **Horizonte** | No aplica. |
| **Actuador** | Impresora Braille: perfora el papel con un mecanismo de baja tensión (5 V). Si no se alcanza a montar, un servo o LED representa la perforación. |
| **Decisión del agente** | Imprimir cuando existe un texto corregido y validado, y la impresora está libre. Decide con reglas (sin LLM), con los límites de abajo. |
| **Estado seguro** | Si la impresora no recibe una orden válida ni el latido del líder en 60 s, deja el perforador arriba y apagado. Descarta órdenes vencidas o repetidas. |
| **Límites** | Máximo 6 impresiones por hora, con 2 minutos entre una y otra. |

La impresora lee el archivo de texto y lo convierte en una matriz de puntos con un script local, sin nube.
