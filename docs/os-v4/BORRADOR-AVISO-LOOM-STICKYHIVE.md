# Aviso de privacidad: Loom, StickyHive y clases grabadas

Borrador de «Prod MAIN» para el dueño, 22 dic 2026. **El dueño lo aprobó ese mismo día («Aplica el
aviso») y quedó como la versión 2026-12-22** de `static/privacidad.html` y de
`server/sin_automatiza/privacidad.html`.

Parte del aviso que hoy está en prod: versión 2026-12-17. Solo cambia lo que hacen el #246, que
procesa grabaciones en prod, y los avisos de altas y bajas de StickyHive. Todo lo que dice este
borrador sale del código; abajo de cada cambio va de dónde.

## Lo que decidiste (22 dic)

1. **En las grabaciones solo sale el equipo.** Por eso no entra un apartado sobre «aparecer en una
   clase», y Loom queda como un proveedor que no recibe datos de los miembros. Si algún día se
   graban sesiones donde participan miembros, el aviso tiene que cambiar antes.
2. **Los mensajes automáticos de StickyHive en la comunidad quedan fuera.** Son DMs, correos y
   comentarios, como «Mención Intro», y son de la comunidad, no de la plataforma. El aviso solo dice
   lo que StickyHive hace para la plataforma. «Son los únicos correos que manda la plataforma» sigue
   siendo cierto.
3. **El CSV del export de Skool no se guarda:** lo borras después de cargarlo. La lista vive solo en
   la base de datos.

## Los cambios

### A. Sección 3, «De dónde salen»

**Hoy dice:**
> No llenas un formulario de registro. Tu correo es el de tu membresía en nuestra comunidad de
> Skool: lo tomamos de la lista de miembros de esa comunidad. De esa lista usamos tu correo, tu plan
> y la fecha de ingreso que figura en ella; la lista también trae el nombre con el que apareces en la
> comunidad. Todo lo demás lo aportas o lo generas tú al usar la plataforma.

**Diría:**
> No llenas un formulario de registro. Tu correo es el de tu membresía en nuestra comunidad de
> Skool: lo tomamos de la lista de miembros de esa comunidad. De esa lista usamos tu correo, tu plan
> y la fecha de ingreso que figura en ella; la lista también trae el nombre con el que apareces en la
> comunidad. **Además, StickyHive, la herramienta con la que administramos la comunidad, nos avisa
> cuando entras, cuando pides cancelar, cuando termina tu acceso y cuando renuevas. Cada aviso trae
> tu correo, tu identificador de Skool y la fecha; el de entrada trae también tu nombre en la
> comunidad, y el de cancelar, hasta cuándo tienes acceso.** Todo lo demás lo aportas o lo generas tú
> al usar la plataforma.

**De dónde sale:**
- `server/skool_eventos_api.py` y `pipeline/dynamo/skool_eventos.py`.
- Tu decisión del 17 dic: las automatizaciones son Joined, Churned, Cancelling y Renewed, sin Card
  Declined. El código también sabe anotar «le rechazaron la tarjeta»; si algún día prendes esa
  automatización, hay que agregarla aquí.

### B. Sección 3, fila «La lista de miembros y las invitaciones»

**Hoy dice:**
> Correo, plan, la fecha de ingreso que figura en la lista y el nombre con el que apareces en la
> comunidad. También una bitácora de las invitaciones: fecha, correo, plan y resultado. Estas listas
> viven en archivos de trabajo nuestros, fuera de la plataforma.

**Diría:**
> Correo, plan, la fecha de ingreso que figura en la lista, el nombre con el que apareces en la
> comunidad y tu identificador de Skool. También las fechas de los avisos de StickyHive (cuándo
> entraste, pediste cancelar, terminó tu acceso o renovaste), si un administrador suspendió o
> reactivó tu cuenta y cuándo, y una bitácora de las invitaciones: fecha, correo, plan y resultado.
> Se guardan en la base de datos de la plataforma, en AWS.

**De dónde sale:**
- Las tablas `miembros` y `actividad` de DynamoDB, desde M5 (16 dic).
- La frase de «archivos de trabajo» ya no era cierta; Panel lo marcó el 17 dic.

### C. Sección 4, «Para darte el servicio»: el primer punto

**Hoy dice:**
> Invitarte a la plataforma si eres miembro de la comunidad.

**Diría:**
> Saber quién es miembro de la comunidad, con la lista de Skool y los avisos de StickyHive, para
> invitarte o dejarte crear tu cuenta, y para revisar quién la dejó.

### D. Sección 4, «Quién puede ver tu información de nuestro lado»

Solo cambian las dos últimas frases.

**Hoy dice:**
> En el OS también puede ver tu nombre en la comunidad, tu ficha, tu avance (qué pasos llevas, cuándo
> empezaste y la última vez que avanzaste) y lo que costaron tus preguntas y tus herramientas. Lo usa
> para saber quién necesita ayuda para arrancar o lleva días sin avanzar, y para escribirte si hace
> falta.

**Diría:**
> En el OS también puede ver tu nombre en la comunidad, tu ficha, tu avance (qué pasos llevas, cuándo
> empezaste y la última vez que avanzaste), lo que costaron tus preguntas y tus herramientas, **y los
> avisos de StickyHive sobre tu membresía**. Lo usa para saber quién necesita ayuda para arrancar o
> lleva días sin avanzar, **para revisar quién dejó la comunidad** y para escribirte si hace falta.

**De dónde sale:** el panel, Miembros → «Bajas por revisar».

### E. Sección 5, «Si dejas la comunidad»: la primera frase

**Hoy dice:**
> Cada cierto tiempo revisamos a mano quién sigue en la comunidad.

**Diría:**
> Cuando StickyHive nos avisa que terminó tu acceso, o cuando revisamos la lista de miembros, un
> administrador revisa tu caso.

El resto del párrafo no cambia, incluida la frase «No es un proceso automático». Sigue siendo cierta:
el aviso solo anota, y suspender lo hace el admin desde el panel.

### F. Sección 6, «Con quién los compartimos»

**Filas nuevas**, al final de «Proveedores que usamos para darte el servicio».

Loom (de Atlassian):
> Guarda y reproduce los videos de las clases grabadas, que se ven desde el Aula de Skool. Recibe el
> video de cada clase y su título; no le enviamos datos de los miembros.

StickyHive:
> Es la herramienta con la que administramos la comunidad de Skool, y tiene acceso a ella y a su
> lista de miembros. Nos avisa cuando un miembro entra, pide cancelar, pierde el acceso o renueva
> (sección 3). Publica por nosotros en Skool las lecciones y los anuncios de las clases grabadas:
> título, resumen, temas y el enlace de Loom. También nos deja leer el calendario de sesiones en vivo.

**AssemblyAI.**

Hoy dice:
> Recibe el audio de tus videos para transcribirlo.

Diría:
> Recibe el audio de tus videos, y el de las clases grabadas, para transcribirlo.

**OpenAI:** se agrega al final de su fila:
> También recibe la transcripción de las clases grabadas, para resumirlas.

El anuncio de cada clase no lo escribe OpenAI. Sale de una plantilla con el resumen, y un admin lo
aprueba (`p_redactar_post`).

**Skool.**

Hoy dice:
> Es el servicio donde vive la comunidad y de donde sale la lista de miembros. Nuestra plataforma no
> le envía tus datos. Lo que haces dentro de Skool se rige por su propio aviso de privacidad.

Diría:
> Es el servicio donde vive la comunidad y de donde sale la lista de miembros, por su exportación y
> por los avisos de StickyHive. Nuestra plataforma no le envía tus datos: por medio de StickyHive
> solo le manda las lecciones y los anuncios de las clases grabadas. Lo que haces dentro de Skool se
> rige por su propio aviso de privacidad.

**De dónde sale:** los pasos del worker (`pipeline/aula_grabaciones.py`): transcribir (AssemblyAI),
resumir (OpenAI), subir_rag (Pinecone, que el aviso ya cubre), subir_loom, subir_aula y publicar_post
(StickyHive). El calendario lo lee `pipeline/sesiones.py`.

### G. Arriba: versión y fecha

La versión pasa a 2026-12-22, o a la fecha en que se publique, y «última actualización» cambia igual.

## Cómo se aplica, cuando lo apruebes

1. **Los textos van en las dos copias:**
   - `static/privacidad.html`, la plantilla;
   - `server/sin_automatiza/privacidad.html`, la que sirve prod mientras /automatiza siga apagada.
2. **La versión:** se cambian `AVISO_VERSION` y `fecha_aviso` en `server/aviso.py`, y las huellas de
   las pruebas.
3. **El PR:** abro un PR a main. Tú lo fusionas y despliegas `aws-media-api` con el sha del merge.
4. **El anuncio va antes del deploy.** La sección 12 promete anunciar el cambio en la comunidad
   antes de que valga. Abajo va un borrador.
5. **El orden:** el aviso tiene que estar arriba antes de procesar la primera grabación en prod, y
   antes de apuntar a prod las automatizaciones de altas y bajas.

## Borrador del anuncio para la comunidad

> **Actualizamos el aviso de privacidad de la plataforma** (irremplazables.xyz/privacidad). Esto es
> lo nuevo:
>
> - StickyHive, la herramienta con la que administramos la comunidad, nos avisa cuando alguien entra
>   o sale, para mantener al día quién puede entrar al OS.
> - Las clases grabadas se guardan en Loom y se publican en el Aula. No les mandamos datos de los
>   miembros.
>
> Vale desde el [fecha del deploy]. Dudas: hola@irremplazables.xyz
