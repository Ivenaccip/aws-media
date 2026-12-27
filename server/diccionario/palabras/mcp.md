Antes, para que una IA usara Google Drive, alguien tenía que hacer una conexión especial. Para otra IA, otra conexión. Y así con cada programa. MCP (Model Context Protocol) es un acuerdo para hacerlo de una sola manera. Lo publicó Anthropic y lo usan muchas empresas.

Con MCP, un programa ofrece sus funciones una vez y cualquier IA compatible las puede usar: buscar un archivo, crear una tarea, leer una base de datos.

## Cómo se ve por dentro
- El «servidor MCP» es la pieza que ofrece las funciones de un programa.
- El «cliente» es la aplicación de IA que las usa, como Claude.
- Cada función se llama herramienta y trae una descripción, para que la IA sepa cuándo le sirve.

## ¿Tengo que saber programar?
Para usarlo, no. Los conectores de Claude ya lo traen adentro. Solo te toca si vas a conectar un programa que no está en la lista: ahí pegas la dirección del servidor que te dé ese programa.

## Ojo
Un servidor MCP desconocido puede ver lo que la IA le manda. Usa los oficiales o los de alguien en quien confíes, y dales solo la credencial que necesitan.
