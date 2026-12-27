SSH es la forma segura de entrar a una computadora que está lejos, por ejemplo tu servidor rentado. Puedes entrar con contraseña, pero una llave es mucho más difícil de adivinar.

Son dos archivos que nacen juntos. La llave pública se deja en el servidor, como una cerradura. La privada se queda en tu computadora y es la única que abre. Aunque alguien vea la pública, no le sirve de nada.

## Cómo se crea
- Abres la terminal y escribes el comando ssh-keygen.
- Aceptas la carpeta que propone y le pones una frase de seguridad.
- Copias el contenido del archivo que termina en .pub.
- Lo pegas en DigitalOcean al crear el servidor.

## Lo que nunca se hace
Compartir la privada, que es la que no termina en .pub. Ni por WhatsApp, ni «para que me ayudes tantito». Si alguien más necesita entrar, que cree la suya y tú agregas su pública.

## Si la pierdes
Desde el panel de tu proveedor normalmente se puede entrar de otra manera y poner una nueva. Haz una copia en un lugar seguro antes de necesitarla.
