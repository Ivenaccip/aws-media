Es un programa de código abierto que conecta un número de WhatsApp con otras herramientas. Lo instalas en un servidor, escaneas un código QR como en WhatsApp Web, y desde ese momento n8n puede leer y mandar mensajes con ese número.

Gusta porque es gratis, se instala rápido y no pide trámites con Meta. El costo escondido está en el riesgo: esa forma de conectarse no está autorizada por WhatsApp.

## Cómo se arma
- Rentas un servidor y lo instalas con Docker.
- Creas una instancia por cada número.
- Escaneas el QR con el teléfono.
- Copias la clave y la guardas como credencial en n8n.

## Cómo bajar el riesgo
Usa un número nuevo, no el principal. Contesta a quien te escribió primero. No mandes mensajes en masa ni a gente que no te conoce: es la forma más rápida de que lo bloqueen.

## Cuándo pasar a lo oficial
Si tu negocio ya depende de ese número, usa la API de WhatsApp Business. Evolution API sirve muy bien para aprender y hacer pruebas.
