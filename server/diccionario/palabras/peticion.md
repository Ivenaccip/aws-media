Internet funciona con pedidos y respuestas. Tu navegador pide una página y el servidor la manda. Tu flujo pide los datos de un cliente y la API se los entrega. HTTP es el idioma en que se hacen esos pedidos, y cuando va protegido se escribe HTTPS.

## Qué lleva una petición
- La URL: a dónde va.
- El [[metodo|método]]: si quieres leer, crear, cambiar o borrar.
- Los encabezados: datos de control, como la clave que demuestra quién eres.
- El cuerpo: la información que mandas, casi siempre en JSON. Cuando solo pides algo, va vacío.

## Cómo leer la respuesta
Siempre llega un número que dice cómo salió:
- 200: todo bien.
- 401 o 403: falta permiso o la clave está mal.
- 404: esa dirección no existe.
- 429: pediste demasiado rápido, espera un poco.
- 500: falló el otro lado, no tú.

## En n8n
El nodo se llama HTTP Request. Si la documentación te da un ejemplo que empieza con «curl», cópialo: n8n lo puede importar y llenar casi todo solo.
