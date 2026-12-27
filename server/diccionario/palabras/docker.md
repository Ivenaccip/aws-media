Instalar un programa en otra computadora suele fallar por detalles: falta una pieza, la versión no es la misma. Docker mete el programa junto con todo lo que necesita en un paquete cerrado. Si funciona en una computadora, funciona igual en la siguiente.

## Tres palabras
- Imagen: el paquete listo para usarse, que se descarga.
- Contenedor: ese paquete ya funcionando.
- Volumen: el lugar donde se guardan los datos aunque borres el contenedor.

## Por qué aparece en las clases
n8n y Evolution API se pueden instalar así. En vez de veinte pasos, copias un archivo que describe todo, escribes un comando en la terminal de tu servidor y quedan funcionando.

## El error que duele
Borrar un contenedor sin haber configurado el volumen. Se va el programa y también tus flujos y tus credenciales. Antes de actualizar, revisa que los datos estén guardados aparte y saca un respaldo.

## ¿Es obligatorio?
No. Si pagas la versión en la nube de tu herramienta, ni te enteras de que existe. Lo necesitas cuando lo instalas tú.
