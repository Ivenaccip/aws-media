En n8n armas las cosas con cuadritos conectados. Cada cuadrito es un nodo y hace una sola cosa. Recibe información del anterior, hace su parte y se la pasa al siguiente.

Lo que viaja entre nodos son datos en formato JSON. Si das clic en uno, ves a la izquierda lo que le llegó y a la derecha lo que entregó. Ahí se encuentran casi todos los errores.

## Los tipos que más vas a usar
- Disparador: arranca el flujo, por ejemplo cuando llega un mensaje.
- Aplicación: hace algo en Gmail, Google Sheets o WhatsApp.
- Decisión: separa el camino según una condición.
- HTTP Request: manda una petición a cualquier servicio que no tenga su propio nodo.
- IA: le pasa el texto a un LLM y recibe la respuesta.

## ¿Y los subnodos?
Son piezas que se cuelgan de un nodo de IA para darle algo extra: qué modelo usa, qué recuerda y qué herramientas puede tocar.

## Consejo
Ponles nombre. «Busca al cliente» se entiende dentro de seis meses. «HTTP Request 4» no.
