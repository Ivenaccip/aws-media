# Borrador: cambios al aviso de privacidad por el OS

**Borrador del panel (13 dic 2026), para que lo corrija el dueño.** La redacción final es tuya
(responsable: Fundamentos AI LLC). Es un texto legal: si tienes abogado, que lo revise.

> **Aplicado el 17 dic 2026 (versión 2026-12-17).** El dueño aprobó el borrador. Entró en las dos
> copias del aviso:
> - `static/privacidad.html`, la plantilla que sirve dev;
> - `server/sin_automatiza/privacidad.html`, la copia que sirve producción.
>
> Las huellas están en `tests/test_rag_paginas.py` y `tests/test_rag_fuera_de_prod.py`.
>
> **Lo que entró:**
> - lo marcado [YA]: §1, §2, §4, §6, §8 (Pinecone y OpenAI) y §9;
> - lo de OS·40: §3, la parte de Resend de §5 y Resend en §8.
>
> **Lo que no entró:**
> - §5 seguimiento (R1–R7 apagadas);
> - §7 suspensión automática: la suspensión la decide el admin, así que la frase «No es un proceso
>   automático» sigue siendo cierta;
> - Zapier: ya no se usa;
> - StickyHive como fuente de altas y bajas.
>
> **Tres frases nuevas que el borrador no traía.** OS·40 volvía falso el texto anterior; el dueño
> las revisa en el PR:
> 1. §2: «Un administrador crea cada cuenta…» → solo puede tener cuenta quien ya es miembro; un
>    administrador te invita o tú la creas en la pantalla del OS con un código a tu correo
>    registrado. El renglón de quien no tiene cuenta suma «o para que crees tu cuenta».
> 2. §3, «Tu cuenta»: «nosotros no la vemos» → la contraseña pasa por nuestro servidor solo para
>    entregársela a Cognito, y no se guarda ni se escribe en los registros.
> 3. §10, «Inicio de sesión»: la pantalla de Cognito y sus cookies valen solo si entras por ella.
>
> **Ajuste de redacción en §5:** la frase de Resend se metió en el renglón que ya existía («Mandarte
> los correos de tu cuenta…»). Se conserva «y son los únicos correos que manda la plataforma»,
> porque sigue siendo cierto mientras R1–R7 estén apagadas.
>
> **Falta antes de prod:**
> - **StickyHive.** Las altas y bajas por StickyHive (`/api/skool/eventos`, de Panel) van a prod en
>   el mismo PR que OS·40, y el aviso no las menciona. Hoy dice que la lista sale del export de
>   Skool y que «Nuestra plataforma no le envía tus datos». Panel redacta esa parte.
> - **Anuncio en la comunidad.** La sección 12 promete anunciar el cambio antes de que valga en
>   producción.
> - **«Archivos de trabajo… fuera de la plataforma».** La fila «La lista de miembros y las
>   invitaciones» (§3) dice que esas listas viven en archivos de trabajo nuestros, fuera de la
>   plataforma. Ya no es cierto: viven en las tablas `miembros` y `actividad` de DynamoDB
>   (`pipeline/dynamo/invitaciones.py`). Lo marcó Panel el 17 dic; el texto lo decide el dueño.

Sale del aviso que ya está publicado (las 14 secciones). Solo cambia lo que el OS hace distinto.
Cada cambio dice: **dónde va**, **qué dice hoy**, **qué diría** y **de dónde sale** (el código). Lo que
no respalda el código no se afirma.

Marcas:

- **[YA]**: el OS ya lo hace en dev; tiene que estar en el aviso antes de abrir el OS en prod.
- **[SI…]**: solo cuando se encienda eso. Hasta entonces, ese texto no entra.
- **[DECIDE TÚ]**: un dato o una regla que solo tú puedes poner.

## Resumen

| # | Sección | Qué cambia | Marca |
|---|---|---|---|
| 1 | Inicio y 1 | La plataforma ahora es el OS (además del Estudio, mientras exista) | [YA] |
| 2 | 3 | Datos nuevos: ficha, roadmap, avance, preguntas a la clase, COI, Biblioteca | [YA] |
| 3 | 3 | Tu nombre visible al buscarte para entrar (por nombre o por correo) | [SI OS·40] |
| 4 | 4 | Seguimiento desde el panel de administración | [YA] |
| 5 | 4 | El código para entrar sale por Resend; correos y avisos automáticos de seguimiento | [SI OS·40] y [SI se encienden] |
| 6 | 5 | Copias de seguridad: de 7 a 35 días | [YA] |
| 7 | 5 | Si dejas la comunidad: suspensión automática | [SI se enciende] |
| 8 | 6 | Proveedores nuevos: Pinecone; OpenAI recibe más cosas; Resend y StickyHive (Zapier ya no) | [YA] y [SI…] |
| 9 | 10 | Tu avance se queda en el navegador aunque cierres sesión | [YA] |
| 10 | — | Cómo se aplica (versión, fecha, prueba) | — |

---

## 1. El OS como plataforma [YA]

**Dónde:** el párrafo de inicio y la sección 1.

**Hoy:** «Dentro, a la plataforma la llamamos «el Estudio».»

**Diría:**

> Dentro, la plataforma tiene dos partes: **el OS**, donde armas tu roadmap, sigues tu avance, le
> preguntas a la clase y usas las herramientas, y **el Estudio**, donde editas tus videos. Cuando este
> aviso dice «la plataforma» habla de las dos.

**De dónde sale:** en dev, «/» ya sirve el OS (`server/os_web.py`, bandera `os_principal`).

**[DECIDE TÚ]:** cuando se apague el Estudio (D-H6), se quita «y el Estudio…» y todo lo que es solo
del Estudio (sección 7, Blotato, MIX, Stripe, fal, Apify, el chat del editor). Eso sería otra versión
del aviso.

## 2. Datos nuevos (sección 3, «Qué datos son») [YA]

**Hoy:** la lista no menciona nada del OS.

**Diría** (renglones nuevos, después de «Tu cuenta»):

> **Tu ficha y tu roadmap.** Lo que escribes en «Cuéntanos», para qué quieres usar la IA, tu nivel,
> qué buscas, el camino que eliges, cuántas horas a la semana le dedicas y tus respuestas a las
> preguntas de la ficha (tu meta, quién eres y de dónde partes, tu tiempo y lo que te frena).
>
> **Tu avance.** Los pasos y misiones que marcas como hechos, los avisos que ya cerraste, cuándo
> empezaste tu roadmap y la última vez que avanzaste. También una bitácora con la fecha de cada paso.
>
> **Tus preguntas a la clase.** Cuando usas «Pregúntale a la clase», tu pregunta se usa para buscar
> la respuesta en las clases y **no se guarda**: ni en nuestra base ni en nuestros registros. Solo
> guardamos cuántas preguntas haces cada día, para el límite diario, y lo que costó cada búsqueda.
>
> **Tus herramientas.** En COI, lo que escribes y lo que responde el modelo **no se guardan**; solo
> cuántas usas al día y lo que costó cada una. En la Biblioteca, los prompts que guardas como tuyos
> (título, para qué sirve, el prompt, categoría y etiquetas) y los que fijas.

**De dónde sale:**

- Ficha y avance: OS·44 (`server/os_avance_api.py` y `pipeline/dynamo/avance.py`, rama de Fase 1).
  La fila del miembro guarda `os_empezo` y `os_avanzo`. La actividad guarda un registro por cada paso.
- Preguntas: `server/os_pregunta_api.py` dice «La pregunta no se guarda: ni en la base ni en los logs
  ni en Langfuse».
- COI: `pipeline/coi.py` dice que no guarda ni registra el texto de la persona ni el de la respuesta.
- Biblioteca: `pipeline/dynamo/biblioteca.py`.

## 3. Tu nombre al buscarte para entrar [SI OS·40]

**Dónde:** sección 2 («A quién aplica») y sección 3.

**Diría:**

> Para entrar al OS te buscas por tu nombre o por tu correo. Antes de que inicies sesión, cualquiera
> que escriba al menos 3 letras de tu nombre, o tu correo completo, puede ver tu nombre, la inicial
> de tu apellido y el mes en que entraste a la comunidad. **Nunca ve tu correo.** Para crear o
> cambiar tu contraseña te mandamos un código **a tu correo registrado**, nunca a uno que alguien
> escriba. Si no quieres aparecer en esa búsqueda, escríbenos a {{correo_privacidad}}.

**De dónde sale:** OS·40 (`server/os_entrar_api.py`, `docs/os-v4/OS40-ENTRAR.md`). Se busca por
nombre o por correo exacto (decisión del dueño). El resultado lleva el nombre con la
inicial del apellido y el mes, nunca el correo. Quien escribe un correo completo sí puede saber si
esa persona está en la comunidad: por eso la frase lo dice.

**Ojo:** hoy no hay forma de esconder a alguien de la búsqueda. Si alguien lo pide, hay que hacerlo
a mano (o agregar un campo); dilo así o quita la última frase.

**[DECIDE TÚ]:** si quien pide no aparecer en la búsqueda entra de otra forma (por ejemplo, con su
correo).

## 4. Seguimiento desde el panel (sección 4) [YA]

**Hoy** («Quién puede ver tu información de nuestro lado»): «Nuestro personal autorizado puede ver,
de cada cuenta: el correo y el identificador, el saldo y los movimientos, la idea que escribes para
cada proyecto, el costo de cada operación y los registros de uso…»

**Diría** (se agrega al final de ese párrafo):

> En el OS también puede ver tu nombre en la comunidad, tu ficha, tu avance (qué pasos llevas, cuándo
> empezaste y la última vez que avanzaste) y lo que costaron tus preguntas y tus herramientas. Lo usa
> para saber quién necesita ayuda para arrancar o lleva días sin avanzar, y para escribirte si hace
> falta.

**De dónde sale:** el panel de administración (`server/panel_admin_api.py`) solo lo abre el grupo
`admin` de Cognito. No hay rol coach (decisión del dueño, 13 dic 2026).

## 5. Correos y avisos de seguimiento (sección 4) [SI se encienden]

**Hoy:**

- «Los envía Amazon Cognito y son los únicos correos que manda la plataforma.»
- «No usamos tus datos para publicidad y no te mandamos correos de novedades ni promociones.»

Con eso, **ningún mensaje automático puede salir hoy**.

**[SI OS·40, ANTES de prod]:** el código para entrar sale por **Resend**, no por Cognito. La primera
frase deja de ser cierta en cuanto OS·40 llegue a prod. Cambia a:

> Los correos de tu cuenta (la invitación y el código para entrar o cambiar tu contraseña) los
> envían Amazon Cognito y Resend.

Si además se encienden las reglas del panel (R1
Bienvenida, R2 Sin roadmap, R3 Sin primer paso, R7 Temporada terminada), la primera frase cambia a:

> Los correos de tu cuenta los envía Amazon Cognito. Además, el OS te puede mandar **correos y avisos
> de seguimiento** sobre tu propio avance: por ejemplo, si no has abierto el OS, si no has armado tu
> roadmap o si no has hecho tu primer paso. No son publicidad. Si no los quieres, escríbenos a
> {{correo_privacidad}} y los apagamos para tu cuenta.

La segunda frase se queda igual: siguen sin ser novedades ni promociones.

**Para los mensajes en Skool** (R4 Enfriándose y R5 En garantía), que los manda una persona:

> Si llevas días sin avanzar, alguien de nuestro equipo te puede escribir por mensaje en Skool.

**[DECIDE TÚ]:**

- Por dónde salen los correos de seguimiento: Cognito no los puede mandar (solo manda la invitación),
  así que sería StickyHive o Amazon SES. El proveedor que elijas entra en la sección 6.
- Si quien no los quiere los apaga con un botón o escribiendo al correo.

## 6. Copias de seguridad: 35 días (sección 5) [YA]

**Hoy** (dos lugares):

- «Copias de seguridad: Las de la base de datos, 7 días.»
- «Copias de seguridad de la base de datos: siguen existiendo hasta que cumplen sus 7 días.»

**Diría:**

- «Copias de seguridad: Las de la base de datos, hasta 35 días.»
- «Copias de seguridad de la base de datos: siguen existiendo hasta que cumplen sus 35 días.»

**De dónde sale:** las tablas del OS en DynamoDB tienen la recuperación a un punto en el tiempo
encendida (`infra/stacks/estado_os.py`), y AWS la guarda 35 días. Los 7 días eran los de Aurora.

## 7. Si dejas la comunidad (sección 5) [SI se enciende]

**Hoy:** «Cada cierto tiempo revisamos a mano quién sigue en la comunidad. Si ya no eres miembro,
dejamos tu cuenta suspendida… No es un proceso automático: depende de esa revisión, así que puede
tardar.»

Esta frase **tiene que cambiar antes** de encender la suspensión automática (regla de
`HANDOFF-FASE1.md` §11). **No se encendió:** con el #238 el panel enseña «Bajas por revisar» y
suspender es a mano, con botón y confirmación. La frase publicada sigue siendo cierta. Si algún día
se enciende, diría:

> Cuando Skool nos avisa que ya no eres miembro de la comunidad, tu cuenta se suspende sola: no
> puedes entrar, pero tus proyectos, tu avance y tu saldo se conservan por si vuelves. Suspender no
> apaga una campaña MIX encendida ni cancela lo que ya está programado en Blotato (sección 7): hazlo
> antes de dejar la comunidad. Si ya no puedes entrar y tienes una campaña encendida, escríbenos y la
> apagamos a mano. Pasados 90 días desde la suspensión, cancelamos la cuenta como se explica arriba.
> Si quieres que cancelemos antes, escríbenos.

**[DECIDE TÚ]:**

- Cómo se entera: Zapier salió el 16 dic 2026. Las bajas llegan por StickyHive
  (`POST /api/skool/eventos`, `server/skool_eventos_api.py`) o por la carga del export de Skool.
- Si los 90 días siguen y si la cancelación también pasa sola.

## 8. Proveedores (sección 6)

**Nuevo [YA]:**

> **Pinecone.** Guarda el texto de las clases de la comunidad para poder buscar en ellas. Cuando usas
> «Pregúntale a la clase», recibe el texto de tu pregunta para buscar la respuesta. No le enviamos tu
> correo, tu nombre ni tu ficha.

**De dónde sale:** `docs/os-v4/HANDOFF-RAG.md` §8: con el embedding integrado la pregunta viaja como
texto, y la ingesta no sube campos personales.

**[DECIDE TÚ]:** la región donde vive el índice `aula-v1`. Se ve en el dashboard de Pinecone. Si no
es Estados Unidos, se dice.

**OpenAI, se agrega [YA]:**

> …y también tus preguntas a la clase, para el filtro automático, y lo que escribes en COI, para
> responderte.

**De dónde sale:** COI usa OpenAI (`server/coi_api.py`). La moderación de las preguntas también va a
OpenAI, sin trazas (`pipeline/moderacion.py` y `server/os_pregunta_api.py`).

**Anthropic [cuando se apague el Estudio]:** sin temporada, el OS no le manda tu ficha a Claude. El
renglón de Anthropic («Atiende el chat del editor») se queda mientras exista el Estudio y se quita
con él.

**Resend [SI OS·40, ANTES de prod]:**

> **Resend.** Manda el código para entrar al OS o cambiar tu contraseña. Recibe tu correo y el
> código. Guarda el registro de cada envío 30 días.

**De dónde sale:** `pipeline/entrar.py` `mandar_codigo` manda a Resend solo `to` (el correo), el
asunto y el cuerpo con el código. Los 30 días son del plan gratis (captura del dueño, 14 dic 2026;
`tools/pricing.json` → `resend`). **[DECIDE TÚ]:** la región de Resend, que se ve en su dashboard.

**Zapier: ya no aplica.** Salió el 16 dic 2026 (decisión del dueño). Las altas y bajas llegan por
StickyHive.

**StickyHive [ANTES de prod, va con OS·40]:**

Lo que era «hoy no entra» deja de ser cierto con el deploy de altas y bajas. StickyHive ve la
comunidad de Skool y, en cada alta o baja, llama a `POST /api/skool/eventos` con tu correo, tu
nombre (en el alta), tu id de Skool y la fecha del evento (`server/skool_eventos_api.py`,
`pipeline/dynamo/skool_eventos.py`). Solo se anota en tu fila de miembro; nadie se suspende solo.
**El texto lo redacta Panel y lo decide el dueño.** Toca dos lugares:

- §6, un renglón de StickyHive como proveedor: qué recibe de Skool y qué nos pasa. El párrafo de
  arriba de la sección y el renglón de Skool dicen que Skool es «de donde sale la lista de miembros».
- §3, «Tu correo es el de tu membresía…»: hoy dice que lo tomamos de la lista de miembros. Con
  StickyHive también llega en el aviso de alta, con tu nombre y tu id de Skool.

El renglón anterior, por si los mensajes de seguimiento salen por StickyHive, sigue en [SI…]:

> **StickyHive.** Es la herramienta con la que administramos la comunidad en Skool. Si te mandamos
> un mensaje de seguimiento, recibe tu nombre en la comunidad y el texto del mensaje.

**Skool:** «Nuestra plataforma no le envía tus datos» sigue siendo cierto: StickyHive nos manda
datos a nosotros, no al revés.

**[DECIDE TÚ], clases grabadas:** si una clase grabada incluye a miembros hablando o en cámara (por
ejemplo, una sesión en vivo), su voz y su imagen pasan por AssemblyAI (transcripción), OpenAI
(resumen), Pinecone (texto), Loom (video) y el Aula de Skool. Si pasa, agrega:

> Si participas en una sesión en vivo que se graba, tu voz y tu imagen pueden quedar en la clase:
> se transcribe, se resume y se publica en el Aula para los miembros.

## 9. Tu avance en el navegador (sección 10) [YA]

**Hoy** («Almacenamiento local»): menciona las credenciales, la lista de trabajos vistos y las notas
del editor.

**Diría** (se agrega):

> En el OS, tu ficha y tu avance también se guardan en tu navegador para que no pierdas lo que llevas.
> **Se quedan ahí aunque cierres sesión.** En un equipo que no es tuyo, bórralos desde la
> configuración del navegador.

**De dónde sale:** `os/src/state/store.tsx` guarda el estado en `localStorage`, y al salir solo
apaga la sesión: «Al salir se apaga; el avance se queda guardado».

**[DECIDE TÚ]:** cuando el avance ya se guarde en la nube (OS·44), se puede hacer que el navegador
lo borre al cerrar sesión. Entonces este renglón cambia a «se borra al cerrar sesión».

## 10. Cómo se aplica

1. Corriges este borrador y me das permiso de tocar `static/privacidad.html`.
2. Se cambia el texto y se sube `AVISO_VERSION` en `server/aviso.py`, junto con la fecha.
3. Se agrega la huella del texto nuevo en `tests/test_rag_paginas.py`.
4. Solo entra lo marcado **[YA]** y lo **[SI…]** que ya esté encendido. Cada cosa que se encienda
   después cambia el aviso otra vez, antes de encenderla.
