Una computadora conectada a internet tiene miles de puertas numeradas, que se llaman puertos. Cada programa usa la suya. El firewall decide cuáles están abiertas, para quién, y cierra las demás.

## Por qué lo necesita tu servidor
A los pocos minutos de tener una IP pública, hay programas automáticos probando si dejaste algo abierto. No es personal: revisan todo internet. Con el firewall, encuentran la puerta cerrada y se van.

## Lo normal para empezar
- 22, para entrar con tu llave SSH.
- 80 y 443, para las páginas web.
- Todo lo demás, cerrado.

## Cómo se pone
En DigitalOcean se configura desde el panel, sin escribir nada. También se puede desde la terminal del servidor.

## El error clásico
Activarlo sin haber permitido el 22. Te quedas afuera de tu propia casa. Revisa esa regla antes de dar clic en guardar.

## No lo es todo
Cuida la entrada, no lo que ya dejaste pasar. Sigues necesitando buenas contraseñas y programas actualizados.
