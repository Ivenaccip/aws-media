Una API puede hacer muchas cosas, y cada una tiene su propia dirección. Esa dirección es el endpoint. Uno sirve para ver tus clientes, otro para crear un pedido y otro para mandar un mensaje.

Casi siempre se forma igual: una base que no cambia y un final que dice qué quieres. Por ejemplo, «api.mitienda.com/clientes» y «api.mitienda.com/pedidos».

## Cómo usar uno
- Búscalo en la documentación del servicio.
- Fíjate qué [[metodo|método]] pide, porque la misma dirección puede leer con GET y crear con POST.
- Cópialo completo. Una letra o una diagonal de más y te contesta con un error 404.
- Agrega tu credencial donde te lo indique.

## Los que recibes tú
También puedes tener el tuyo. Cuando n8n te da una dirección para que otro servicio le avise de algo, eso es un webhook: un endpoint que espera a que le lleguen datos.

## URL y endpoint
Todo endpoint tiene una URL. No toda URL es un endpoint: la de un periódico enseña una página a una persona, y la del endpoint le contesta a un programa.
