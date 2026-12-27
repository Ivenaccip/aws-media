Una variable es una caja con etiqueta. La etiqueta no cambia, y lo que hay adentro sí. Escribes «Hola, [nombre]» una vez, y el programa cambia [nombre] por lo que toque en cada mensaje.

Sin variables tendrías que hacer un flujo para Ana y otro para Luis. Con ellas haces uno que sirve para todos.

## Dónde las usas
- En una plantilla de WhatsApp: nombre, fecha, número de pedido.
- En n8n: arrastras un dato de un nodo a otro y aparece entre llaves dobles, como {{ nombre }}.
- En un prompt que reutilizas: «escribe un anuncio para [producto] dirigido a [cliente]».

## Errores típicos
- El dato viene vacío y sale «Hola, ». Pon un valor por si falta, como «Hola, ¿qué tal?».
- El nombre no coincide. «Nombre» y «nombre» no son lo mismo para un programa.
- Quedó escrito el hueco tal cual, y al cliente le llegó «[nombre]». Mándate una prueba siempre.

## Variable y parámetro
Se parecen. La variable es la caja. Un parámetro es un dato que alguien te pide para poder trabajar.
