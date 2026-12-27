La dirección dice a dónde va la petición. El método dice qué quieres hacer ahí. Son pocos y siempre se escriben en mayúsculas.

## Los que vas a ver
- GET: «enséñame». Solo lee y no cambia nada.
- POST: «toma esto». Crea algo nuevo o entrega datos, como un formulario.
- PUT y PATCH: «corrige esto». Cambian algo que ya existe.
- DELETE: «bórralo».

## Un ejemplo con tus clientes
La misma dirección, «/clientes», hace cosas distintas. Con GET te da la lista. Con POST agrega a Ana. Si te equivocas de método, el servidor suele contestar con un error 405, que quiere decir «aquí eso no se puede».

## Cuál escoger
No lo adivines: la documentación de la API lo dice junto a cada endpoint. En n8n es la primera opción del nodo HTTP Request.

## Ojo al probar
Un GET lo puedes repetir cien veces sin problema. Un POST repetido puede crear cien pedidos o mandar cien mensajes. Prueba con datos falsos y revisa bien antes de usar DELETE, porque muchas veces no hay forma de regresar.
