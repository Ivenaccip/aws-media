# Irremplazables OS v4 — plan por fases

Fuente: prototipo «Irremplazables OS — Experiencia guiada v4» (canvas de claude.ai,
artifact `ef53f158-4f53-4091-86ff-fde71cced5a4`) + las decisiones del dueño del
proyecto sobre cada sección (diciembre 2026).

Organización viva: tablero de Trello **«Irremplazables OS v4»** (una lista por fase,
etiquetas *Principal* / *Secundaria*). Este archivo es el respaldo escrito: si
Trello y este archivo no coinciden, gana lo último que decidió el dueño, y se
corrigen los dos.

Código del frontend nuevo: `os/` (app aparte; no toca `web/` ni `static/`).

---

## Cómo leer las fases

| Fase | Qué entra | Quién lo hace |
|---|---|---|
| **Fase 1 · Frontend** | Todas las pantallas del miembro que sí van, con datos de muestra y estados. Sin lógica real. | Claude (esta sesión) |
| **Fase 1 · Lógica / back** | Conectar lo anterior: login real, Skool, IA, RAG, planes. | El dueño + otra sesión |
| **Fase 2** | Miembros, perfil de otro miembro, Bóveda, Leaderboard. | Después |
| **Fase 3** | Panel de administrador completo (secciones 12, 13 y 14). | Después |

Secciones del prototipo (numeración del canvas):

| # | Sección del prototipo | Decisión | Fase |
|---|---|---|---|
| 1 | Entrar: te busca y te reconoce | Tal cual | 1 |
| 2 | Bienvenida con la llama y recorrido | Tal cual, recorrido reducido | 1 |
| 3 | Tu ficha, tu camino y tu premio | Reducida (ver abajo) | 1 |
| 4 | La llama arma un rompecabezas | Sí, con animación pieza por pieza | 1 |
| 5 | Tu espacio (perfil, roadmap, herramientas…) | Parcial | 1 / 2 |
| 6 | Inicio en cada momento | Sí, con misiones | 1 |
| 7 | Miembros y ficha en otros momentos | Documentar | 2 / 3 |
| 8 | Ayuda y guías de primera vez | **Descartada** por ahora | — |
| 9 | Cuando algo falta o no sale | **Obligatoria** | 1 |
| 10 | La temporada en otros momentos | Sin decidir (propuesta abajo) | ❓ |
| 11 | Según la cuenta (anual / mensual / sin conectar) | Sí | 1 |
| 12–14 | Administrador | Documentar | 3 |
| — | Leaderboard con niveles | Documentar | 2 |

---

## Fase 1 · Frontend (lo que se construye ahora)

Enfoque: paletas, diseño, distribución, UI/UX y acomodar la información.

**Ilustraciones de la llama (3 dic 2026):** ya están puestas las de la carpeta de
Drive del dueño: 10 poses y 5 caras en `os/src/assets/llama/`. Su tabla (qué pose
sale en qué pantalla y cuáles quedaron sin usar) está en
`os/src/assets/llama/LEEME.md`. Si falta un archivo, `<Llama/>` dibuja el
marcador.

### 1 · Entrar (tal cual el prototipo)

- **Encuentra tu lugar**: buscador por nombre (desde 3 letras), lista de
  coincidencias con avatar, nombre corto y mes de ingreso.
- **¿Eres tú?**: tarjeta de confirmación, «Sí, mándenme el código» / «No, buscar otra vez».
- **Escribe tu código**: 6 dígitos, reenvío, ayuda «¿No te llega el código?».
- **Entra con tu nombre** (cuenta nueva): nombre + correo de la membresía.
- Panel derecho oscuro «Lo que vas a tener».
- Estados (sección 9): sin resultado; cuenta nueva con el nombre ya puesto.
- **Cerrar sesión** (agregado el 3 dic 2026, no estaba en el prototipo): tu
  nombre arriba a la derecha y al pie del lateral abre el menú de tu cuenta
  (Mi perfil · Ver el recorrido otra vez · Cerrar sesión). Al salir vuelves a
  Entrar con el aviso «tu avance queda guardado»; sin sesión solo se ven las
  pantallas de acceso (atrás no te regresa adentro). Si vuelve la misma
  persona, entra directo a Inicio con su avance; si entra otra, empieza de
  cero.

> Back pendiente: el buscador consulta miembros que hoy vienen del export de
> Skool. El dueño entregará una herramienta de *reverse engineering* para
> aprender cómo se descargan los perfiles de Skool automáticamente.

### Orden del flujo (revisión del dueño, 3 dic 2026)

Entrar → Bienvenida → **Ficha (3 pasos)** → **la llama arma la temporada
(rompecabezas)** → **regalo COI como ventana sobre Inicio** → **recorrido**
que **empieza en Herramientas, señalando el COI**, y sigue por cada sección →
**Mi roadmap**.

(Antes el recorrido iba antes de la ficha y el premio era una pantalla entre la
ficha y el rompecabezas.)

### 2 · Bienvenida + recorrido (reducido)

- Bienvenida: logo arriba a la izquierda, título largo en dorado «Te damos la
  bienvenida, {nombre}» y, abajo, la llama hablando en **un solo globo cuyo
  texto cambia** (no se apilan; cambio del 3 dic 2026): (1) se presenta,
  (2) primero armamos tu ficha en 3 pasos y te enseña la plataforma, (3) al
  terminar te da tu regalo, COI sin límite (31 dic 2026). Ver «Cómo habla la llama» abajo.
  Con la tercera frase aparece «Empezar mi ficha». El nombre de la llama vive en
  `LLAMA` (`os/src/data/contenido.ts`) y **falta definirlo**.
- Recorrido **reducido a las paradas prioritarias de la columna izquierda**.
  Va **después del regalo** y, como el regalo termina con «Ver dónde está mi
  herramienta», **arranca en Herramientas con la tarjeta COI resaltada** (el
  globo de la llama se pone a su lado y la señala; en el teléfono va abajo).
  Orden (3 dic 2026): **Herramientas (COI)** → Inicio → Mi roadmap
  → Beneficios → Miembros. En cada parada se abre esa sección detrás (atenuada)
  y se resalta su botón del menú. Al terminar o saltarlo, Mi roadmap. Las
  paradas viven en `TOUR` (`os/src/data/contenido.ts`).
- Miembros es fase 2: en el menú aparece con la marca **«Pronto»** y su parada
  del recorrido lo anuncia como «muy pronto» (ver decisión abierta D1).
- Bóveda sale del recorrido y del menú (fase 2).

### 3 · La ficha (3 pasos) + premio

- **Paso 1 · Cuéntanos**: texto libre con ejemplo y dictado. **Sin chips de
  «lo que vamos entendiendo»** (quitados el 3 dic 2026: con la barra de 3 tramos
  confundían, ¿eran 3 o 4 pasos?). La **única** barra es la de regalo: cada cosa
  que detectamos en el texto (meta, punto de partida, tiempo, freno) llena una
  cuarta parte de su primer tramo, sin mostrarlo como lista. El análisis del
  texto es por reglas (regex), sin costo de IA, portado del prototipo.
- **El regalo se mueve**: al entrar a cada paso la cajita se sacude 3 veces y
  para; cada vez que la barra avanza, brinca; también se sacude al pasarle el
  cursor. Con movimiento reducido se queda quieta.
- **Paso 2 · Esto entendimos**: **NO** el formulario grande. Solo tres preguntas,
  **sin nada marcado de antemano: la persona elige** (cambio del 3 dic 2026;
  antes llegaban marcadas con lo deducido). «Elegir mi camino» se habilita al
  contestar las tres; cada respuesta llena un tercio del segundo tramo. Sin el
  bloque «De lo que escribiste» (quitado el 3 dic 2026). Las preguntas van en
  **3 columnas más altas que anchas**, con las opciones una debajo de otra (en
  el teléfono, una columna):
  1. ¿Para qué quieres la IA? (varias)
  2. Tu nivel con la IA (una)
  3. ¿Qué buscas conseguir? (una)
- **Paso 3 · Tu camino y tu ritmo**:
  - Los **4 caminos en una fila de 4**: Empezar desde cero, IA en mi negocio,
    Vender IA a clientes, Crear audiencia con IA. El recomendado lleva su
    marca. (La vista 1×4 del camino elegido se quitó el 3 dic 2026.)
  - **Horas a la semana con un control deslizable** (slider) de **1 a 12 h**,
    con etiquetas en 3, 6, 9 y 12 y una raya por hora que se pinta al avanzar.
  - **Sin** «meta a un año» y **sin** «foco de este mes».
  - Botón final: **«Armar mi ruta personalizada»** (antes «Armar mi
    temporada»).
- **Barra de regalo** visible en los 3 pasos: «Llevas el 33 % del camino para
  obtener tu regalo» → 66 % → 100 %. Es **la única barra de avance** de la
  ficha y se va llenando mientras la persona escribe y contesta.
- **Tu premio: COI** después del rompecabezas, como ventana sobre Inicio.
  Lleva (revisión del 3 dic 2026): la barra de regalo al 100 %, el título
  **a todo lo ancho** «Tu regalo es COI sin límite, {nombre}», la tarjeta
  negra del COI (con «Paso 1 de tu temporada · {camino}») y, abajo, **la llama
  celebrando con un globo** cuyo texto cambia en tres frases:
  1. «¡Tu regalo es COI sin límite! COI significa Contexto, Objetivo e
     Instrucciones.»
  2. «¡Esta herramienta te ayudará a hacer buenos prompts para que la IA
     construya lo que quieres lograr!»
  3. «Encontrarás esta herramienta en la sección de Herramientas.»

  Con la tercera frase, **un solo botón**: «Ver dónde está mi herramienta», que
  abre el recorrido. Sin el texto «Por terminar tu ficha…» y sin «Usar mi COI
  ahora».
- **Cómo habla la llama** (Bienvenida y regalo, componente `Charla`): un solo
  globo; puntitos de «escribiendo», la frase, y cambia a la siguiente cuando da
  tiempo de leerla (2 a 5 s según lo larga). El globo guarda el alto de la
  frase más larga para que nada brinque. Unos puntos abajo marcan en qué frase
  va; al terminar, esos puntos sirven para volver a leer cualquier frase. Un
  toque adelanta. Con movimiento reducido el globo muestra las tres frases
  juntas y el botón de una vez.

### 4 · El rompecabezas

- Las piezas sueltas viajan a la **caja negra** y se ensamblan **una por una**
  (animación): esquinas → bordes de arriba y abajo → lados → centro.
- Frases de la llama en cada etapa; «Empezar mientras se arma».
- **Acomodo (3 dic 2026)**: en escritorio, a la izquierda «Tu mapa está listo»
  y sus pasos («Cómo lo armé»); a la derecha, la caja negra armándose, con la
  bandeja de piezas debajo. **Sin la tarjeta «Tu camino»**. Al terminar aparece
  **dentro de la caja negra** un botón blanco **«Recibir mi regalo»** (ya no va
  debajo de la lista). En tableta y teléfono va todo en una columna: título,
  caja, pasos.
- Estado de error (sección 9/10): si la IA no contesta, se queda a la mitad y
  ofrece «Pedirlo otra vez» / «Ver la versión sencilla».

> Back pendiente: el armado real combina la ficha con un **RAG en Pinecone**
> (clases del Aula + videos embebidos). Lo hace el dueño en otra sesión.
> Diseño y contrato: `docs/os-v4/HANDOFF-RAG.md`.

### 5 · Tu espacio

| Pantalla | Fase 1 | Notas |
|---|---|---|
| **Inicio** | ✅ | Lo del día a día (ver abajo). Antes se llamaba «Mi perfil». |
| **Mi perfil** | ✅ | Separado de Inicio el 3 dic 2026: tu foto y tus medallas (ver abajo). Se abre desde tu nombre; no va en el menú. Desde el 24 dic las medallas dicen «Próximamente». |
| **Mi roadmap** | ✅ | Solo la parte de semanas (1 a 4), muy visual. Sin «paso 4» de detalle, sin «5 respuestas listas», sin «Ya lo construyeron». Cada paso tendrá un enlace que llegará del RAG. |
| **Herramientas** | ✅ | Categorías **Central, Marketing y Automatizaciones** (el dueño las llena). **Sin sistema de créditos**. |
| **Beneficios** | ✅ | Hostinger VPS, Hostinger, Blotato, Namecheap, Club Anual Irremplazable. Enlaces los entrega el dueño. Distingue mensual vs. anual. |
| Miembros | ⏭ Fase 2 | En menú como «Próximamente». |
| Perfil de otro miembro | ⏭ Fase 2 | |
| Bóveda | ⏭ Fase 2 | |

**Inicio · versión C «Lo que has construido» (3 dic 2026, la eligió el dueño
entre tres en el lienzo de Inicio):**

1. **Tu siguiente tarea**, compacta y oscura: «Hola, [nombre] · semana N de 4 ·
   tu siguiente tarea, N min», el nombre del paso, «[N] personas de tu camino la
   hicieron esta semana» con sus caras, y «Seguir con esta tarea» (o «Empezar
   mi temporada»), que lleva al roadmap.
2. **Lo que has construido**: lo que dejó cada paso terminado (`obra` de cada
   paso en `PASOS`), lo más nuevo primero: «N cosas hechas con IA en N semanas».
   Se ven 4 y «Ver todo»; al final, en punteado, «Lo siguiente: …», que aparece
   al terminar el paso que toca. Las imágenes dicen «[tu imagen]» hasta que
   llegue la de verdad.
3. **Pregunta del día**, de la última clase que viste (`PREGUNTAS`, de
   muestra): tres opciones; al contestar dice si acertaste y por qué.
4. **Tu nivel en Skool**: tu foto con el número de nivel, «Nivel [N] · [N]
   puntos», lo que falta para el siguiente, tus 6 medallas en chico (llevan a
   Mi perfil) y «Ver la tabla de líderes en Skool». Sin cuenta conectada:
   «Unirme en Skool». Los números llegan con el back (hoy van entre corchetes).
5. **Tareas por hacer** en una franja: «Te faltan: …» y «Ver las tareas» abre
   la lista de siete. Se va cuando completas las siete.

Se fueron de Inicio: la cabecera con tu foto (ya está en Mi perfil), «Ya la
hice», el panel «Te sirve para esta tarea», la tarjeta de medallas, Tu
suscripción, Tus próximos premios y la tarjeta de sesiones (vive en el aviso
de la esquina). **Invita y gana** pasó al menú de tu cuenta: «Invita y gana:
copiar mi enlace» ([recompensa por definir]).

**Mi perfil (3 dic 2026, el dueño eligió la vitrina + niveles):**

1. Tu foto (la de Skool cuando llegue el back; hoy, tus iniciales), tu nombre,
   tu camino, tu ritmo y tu plan. Botón «Mi perfil en Skool».
2. **Mis medallas**: vitrina de 6 en 3 × 2 (2 × 3 en el teléfono). Cada una
   tiene su forma (círculo, hexágono, octágono, escudo) y **sube de nivel con
   el uso: bronce → plata → oro → diamante**. Debajo de cada una: su nivel, una
   barra hacia el siguiente nivel y «Te faltan N … para plata» (los puntos de
   escalera se quitaron el 3 dic: basta la barra). Apagada se ve gris con lo
   que hay que hacer.
3. Pie: «Mientras más usas cada herramienta, más sube su medalla» + «Ir a
   Herramientas».

> **Las medallas son de muestra** (COI, Prompts, En vivo, Constancia,
> Certificado Fundamentos IA). La de Imagen (1 · 10 · 30 · 50) salió el 8 dic
> 2026: Imagen y la Copiadora de estilos se apagan con los créditos (OS·29);
> si regresan lo decide D·8. Ya pedida por el dueño: Certificado Fundamentos IA en lugar de Buena mano (cuenta
> lecciones del curso: 1 · 5 · 10 · 20, diamante = terminarlo; el total de
> lecciones es de muestra). El dueño dará las reales: se cambian solo en `MEDALLAS`
> (`os/src/data/contenido.ts`), con sus 4 umbrales cada una. Los números de
> cada persona hoy salen de su avance (`cuentas()` en `os/src/lib/medallas.ts`);
> con el back vendrán de su uso real.

**Sin datos de muestra para los miembros (24 dic 2026, lo pidió el dueño).**
Lo que no tiene back dice «Próximamente» en vez de un número entre corchetes o
inventado:

- Inicio: «Tu nivel en Skool» dice «Próximamente» (se queda «Ver la tabla de
  líderes en Skool»); «Cuántas personas de tu camino la hicieron esta semana»
  dice «Próximamente», sin caras. Sin la pregunta del día ni las medallas.
  «Lo que has construido» ya no lleva «[tu imagen]». Nueva tarjeta del **canal
  de WhatsApp** junto a la de Skool.
- Tareas por hacer: conectar Skool, armar el roadmap y la primera tarea se
  marcan solas con los datos; presentarse, WhatsApp, la sesión en vivo y el
  beneficio se marcan solo al tocar su botón (`os/src/lib/misiones.ts`).
- Herramientas: las 6 sin pantalla (Agenda, Competencia, Métricas,
  Publicaciones automáticas, Constructor, Asistente) dicen «Próximamente» y no
  tienen «Abrir». Sin el pie «Lista de muestra».
- Invita y gana (menú de tu cuenta): abre los referidos de Skool en otra
  pestaña. Texto (desde el Inicio en 3 niveles): «Ganas el 50% de la
  mensualidad de cada persona que invites, mientras siga inscrita.»
- Mi perfil: «Mis medallas · Próximamente». El código de medallas se queda
  (`lib/medallas.ts`, `Medalla.tsx`), sin usarse.
- Rompecabezas: «Cómo lo armé» cuenta del roadmap real de tu camino (clases,
  pasos, entregas, herramientas, horas); sin la actividad de Skool ni conteos
  fijos.
- Fuera de local, COI, Biblioteca y Pregúntale a la clase ya no caen a la
  vista de muestra: si el API no contesta, dicen que no pudieron conectar.

**Inicio en 3 niveles y voto del nombre de la llama (24 dic 2026, lo aprobó el
dueño; diseño: artefacto «Propuestas para Inicio», Main, Nombre y Gracias).**

- Nivel 1, la parte negra a todo lo ancho: saludo, semana, minutos, el título
  del paso, la llama y los 4 pasos de la semana (los hechos con palomita, el de
  hoy en crema). Botón «Continúa con tu clase pendiente», o «…tu tarea
  pendiente» si el paso no tiene clase. Sin roadmap, temporada terminada, se
  enfría y error al cargar dicen lo de antes, dentro de este nivel.
- Nivel 2, «Mis herramientas»: COI, Biblioteca y Pregúntale a la clase, con
  «Ver todas» y los mismos bloqueos que Herramientas (`os/src/lib/herramientas.ts`).
- Nivel 3: «Invita y gana el 50%» (la llama saluda, abre los referidos de
  Skool) y, al lado, el canal de WhatsApp. Texto del 50% (igual en el menú de tu
  cuenta): «Ganas el 50% de la mensualidad de cada persona que invites, mientras
  siga inscrita.»
- Salen de Inicio: las tareas por hacer, «Lo que has construido» y el nivel de
  Skool. El aviso de la siguiente sesión sigue en la esquina.
- Ventana «¿Cómo me llamo?» (`os/src/components/VotoLlama.tsx`,
  `os/src/lib/llama.ts`): sale una vez por persona, vote o no; solo en Inicio,
  con el roadmap armado, si `GET /api/os/llama` dice abierta y no visto; al
  salir llama a `POST /api/os/llama/visto`; si el GET falla, no sale. Nunca sale
  sobre el regalo ni el recorrido. Opciones Lama, Lami y Otro nombre (hasta 20
  caracteres); «Votar», «Ahora no» y Escape. Al votar, la llama agradece con el
  nombre elegido y da la insignia «Le puse nombre a la llama», que sale en Mi
  perfil (las demás medallas siguen en «Próximamente»). La llama no tiene nombre
  en ningún otro lado mientras la votación está abierta.
- El back (`/api/os/llama*` y `/api/admin/llama`) lo hace Fase 1 en su PR.
  Mientras no esté: en local sin API sale la muestra (se guarda en este
  navegador); fuera de local no sale la ventana y el panel dice que falta el back.

**Pregúntale a la clase con respuesta escrita (24 dic 2026, lo pidió el dueño
vía «Prod MAIN 2»; ese mismo día decidió que contesta SIEMPRE).**

- `POST /api/os/pregunta {texto}` ahora puede traer `respuesta: {parrafos:
  [{texto, citas}]} | null`, `fuentes: [{n, leccion_id, curso, titulo, url,
  inicio_s, fragmento}]`, `fuera_de_tema` y `guarda` (back de Fase 1, en su PR).
- La pantalla enseña la pregunta, «Tu respuesta» en párrafos y abajo «Clases de
  donde salió» (curso, título, minuto, fragmento y «Ver la clase»). Un párrafo
  con citas lleva sus números (tocarlos lleva el foco a su fuente); uno con
  `citas: []` es información general y se marca «Información general».
- alta: la respuesta con sus fuentes. parcial: aviso arriba «Tus clases lo
  explican en parte; lo demás es información general.». ninguna: aviso arriba
  «Esto no viene en tus clases. Te contesto con información general: revísala
  antes de decidir.», sin lista de fuentes ni citas.
- `fuera_de_tema: true`: solo la línea amable del back (de `respuesta.parrafos`),
  sin aviso ni fuentes.
- «ninguna» sin párrafos (el back de Ivenaccip/aws-media#262 manda `respuesta: null`
  y ahí no gasta uso): la tarjeta de siempre, «No encontramos esto en las clases».
- 429 `demasiados_intentos` (#262, tras 20 «ninguna» o fallos en el día): el texto
  del servidor, sin «Intentar otra vez».
- `guarda: true` (en GET /estado o en la respuesta): debajo del cuadro, «Guardamos
  tu pregunta sin tu nombre para mejorar las clases. No escribas datos
  personales.». Si es false o no viene, no se dice nada de guardar.
- Aviso al pie (alta y parcial): «La respuesta la escribe una IA con lo que dicen
  las clases. Si es algo importante, revisa la clase.» Sin botón grande de «Ver
  esta clase» por ahora.
- Espera de hasta ~25 s: «Buscando…», «Leyendo lo que dicen las clases…» y
  «Escribiendo tu respuesta…». Si falla, la pregunta se queda escrita y hay
  «Intentar otra vez».
- 3 preguntas de ejemplo para tocar (llenan la caja, no la mandan).
- Junto al contador: «Si algo falla, esa pregunta no cuenta.» (con el back nuevo
  toda respuesta gasta uso, también «ninguna»).
- Si el back no manda `respuesta` ni `fuentes` (el de prod al 24 dic), la
  pantalla sigue como antes: la clase y el minuto, sin IA.
- Todo se pinta como texto (nunca HTML) y la pantalla no guarda la pregunta en
  el navegador.

**COI público (31 dic 2026).** COI abre siempre, con o sin ficha, y con cuenta no
tiene límite. El regalo de la ficha pasa a ser «COI sin límite». Sin cuenta, la
tarjeta de COI abre la página pública `/coi`, con 3 al día.

**Otros cambios del 24 dic 2026.** COI sube a 5 al día (el tope lo manda el
API; la muestra local dice 5). Biblioteca ya no promete la medalla Prompts (las
medallas siguen en «Próximamente»); la misión de guardar 3 prompts se queda.
Ficha: sale «La afinidad es de muestra.». Los íconos de los botones ya no se
encogen (en 390 px la flecha de «Continúa con tu clase pendiente» se veía como
un punto).

### 6 · Inicio en cada momento

> Desde el 24 dic 2026 Inicio va en 3 niveles (arriba): sin «Tareas por hacer» ni
> «Lo que has construido». Lo de abajo es la versión anterior.

- Primer día, a la mitad, cuando se enfría, temporada terminada: con «Tareas por
  hacer / siguiente tarea» (lo que el prototipo llamaba «Arranca tu temporada»).
  Cuando se enfría o termina la temporada, su tarjeta toma el lugar de «Tu
  siguiente tarea» y «Lo que has construido» se queda (al terminar, son las 15
  cosas de la temporada).
- **Sin roadmap** y **cuenta nueva sin conectar**: se quedan como casos de error.

### 9 · Cuando algo falta o no sale (obligatoria)

Cuéntanos sin escribir · Entrar sin resultado · Cuenta nueva con el nombre ya
puesto · Herramientas sin resultados · Roadmap sin armar.

### 11 · Según la cuenta

- **Anual**: sin anuncio, descuentos activos, acceso al Club Anual.
- **Mensual**: ve el anuncio del plan anual; beneficios anuales bloqueados.
- **Cuenta nueva sin conectar**: caso de error con «Unirme a la comunidad».

> Back pendiente: saber el plan de cada persona (API de Skool o reverse
> engineering). Hoy: en el export de Skool, precio 0 o vacío = plan anual
> (categoría «FAI») — ver `pipeline/invitaciones.py`.

### Próximas sesiones

- **Aviso abajo a la derecha** (3 dic 2026, lo pidió el dueño; antes eran dos
  chips en la barra de arriba): la siguiente sesión con su nombre, el día y la
  hora (CDMX, y abajo Bogotá y Quito) y el botón «Ir al evento en Skool», que
  abre la página del evento. Se minimiza a una pastilla y se recuerda mientras
  dure la visita; en el teléfono empieza minimizado, encima de las pestañas.
- **De dónde salen (18 dic 2026, lo pidió el dueño):** del calendario REAL de
  Skool, por StickyHive (`list_events`). `GET /api/os/sesiones`
  (`server/os_sesiones_api.py`) lo guarda en DynamoDB (`sistema`, una fila) y lo
  vuelve a pedir cada 3 días; un admin lo fuerza antes abriendo
  `/api/os/sesiones?actualizar=1` (p. ej. después de cancelar en Skool las
  sesiones de las vacaciones). Si en dos semanas no hay sesiones, busca 14 y 28
  días después. Si StickyHive falla se enseña lo guardado; sin calendario, el
  aviso no sale. Ya no hay calendario de muestra ni `EVENTO_URL`.
- **Liga:** el botón abre el calendario de Skool. StickyHive no trae la liga de
  cada evento; falta confirmar su formato con una liga real.
- **Cuando está en vivo** dice «En vivo ahora · Empezó a las …» y «Entrar en Skool».
- **Campana** (19 dic 2026, la pidió el dueño): suena una vez al empezar la
  sesión si el OS está abierto, o al abrirlo en sus primeros 10 minutos; no se
  repite al recargar ni con dos pestañas. El botón de la campana del aviso la
  silencia (se recuerda en el navegador). El sonido es `chime-reward` de la
  librería SFX, copiado a `os/src/assets/sonidos/` con su procedencia. Sin un
  primer toque en la página el navegador no deja sonar; con el OS cerrado no suena.
- **Ya no hay tarjeta en Inicio** (se quitó con la versión C): el aviso es el único lugar.
- **Se quitan del lateral** (el lateral queda solo para navegar).
- El aviso «Todavía no vemos tu correo en la comunidad» mide lo mismo que la
  tarjeta de Mi perfil (920 px) cuando estás ahí.

---

## Fase 1 · Lógica / back (backlog, no se toca en esta sesión)

> **Decisión del back (6 dic 2026): Lambda + DynamoDB, sin Aurora.** La app de
> edición de video se va, y con ella la razón de tener Aurora.
>
> ```
> Navegador ──► API (la Lambda de hoy, fuera de VPC, detrás del HttpApi)
>                  ├─ ¿es miembro?  → export de Skool como archivo en S3
>                  ├─ su avance     → DynamoDB, una fila por persona
>                  └─ /admin        → DynamoDB, lee las filas y suma
> ```
>
> - **Por qué:** la Lambda no guarda nada entre llamadas; lo que cobra es la
>   base de atrás. Aurora Serverless v2 tiene en producción un piso de 0.5 ACU
>   (`infra/stacks/db.py`), que con `pricing.json` → `aws_infra.aurora` da
>   0.5 × $0.12 × 730 h = **$43.80 dólares al mes** aunque nadie entre.
>   DynamoDB en modo **bajo demanda** no tiene piso: si nadie entra, no cobra.
> - **Modo bajo demanda, no aprovisionado.** El precio por hora que sale primero
>   al buscar (WCU y RCU por hora) es del modo aprovisionado, que vuelve a ser un
>   piso. Precios en `pricing.json` → `aws_infra.dynamodb` (bajo demanda y
>   almacenamiento sacados de resultados de búsqueda: confirmarlos en la página
>   de AWS antes de citarlos fuera del repo).
> - **Orden de magnitud (ejemplo, no medido):** 1,000 miembros × 20 visitas al
>   mes × (10 lecturas + 3 escrituras), filas de unos 2 KB, más el panel
>   abierto 30 veces al día leyendo todas las filas ≈ 0.33 millones de unidades
>   de lectura y 0.12 millones de escritura ≈ **$0.12 dólares al mes**. Los
>   datos caben de sobra en los 25 GB gratis.
> - **El mapa de la migración** (qué pasa con cada una de las 26 tablas, las 5
>   tablas de DynamoDB y los pasos M0 a M6) está en
>   [`MIGRACION-DYNAMO.md`](MIGRACION-DYNAMO.md).
> - **Apagar la app de edición y Aurora es un paso aparte**, que confirma el
>   dueño: en producción la base tiene protección contra borrado y deja una
>   instantánea final (`infra/stacks/db.py`). Antes, exportar lo que se quiera
>   guardar.

| Tarea | Notas | Bloqueada por |
|---|---|---|
| Tablas de DynamoDB (miembros y avance) | Modo bajo demanda, clase Standard, con respaldo continuo (PITR) encendido: con pocos MB de datos cuesta casi nada y permite volver a cualquier minuto de los últimos 35 días. Una fila por persona: avance, ficha, medallas, actividad. El panel suma esas filas | — |
| Import del export de Skool | Hoy escribe en Aurora (`pipeline/invitaciones.py`, tabla `invitaciones_miembros`): reescribirlo contra `os-miembros`. Pasa a semanal: detecta bajas y altas que Zapier no avisó | — |
| Altas por Zapier | Skool → Zapier → `POST /api/altas` → `os-miembros` → Cognito. Secreto compartido e idempotente por correo. Ver `MIGRACION-DYNAMO.md` §8 | DNS del correo (OS·35) · SES fuera de sandbox (M26) · campos del Zap |
| DNS del correo en irremplazables .xyz, .ai y .si (OS·35, lo hace el dueño) | Pedido el 6 dic 2026. En .xyz (Cloudflare) ya están la identidad del dominio en SES y los 3 CNAME de DKIM: faltan el MAIL FROM `mail.irremplazables.xyz` (MX `feedback-smtp.us-east-1.amazonses.com` + TXT `v=spf1 include:amazonses.com ~all` en `mail`) y DMARC en `_dmarc` (`p=none`). `mail.` es un subdominio técnico, no un remitente: el remitente sigue siendo `hola@irremplazables.xyz`. Recomendación: invitar desde un solo dominio (el pool firma con una sola dirección y la cuota de SES es de la cuenta); .ai y .si, si no mandan, solo se protegen (`v=spf1 -all` y DMARC `p=reject`). Checklist completo en la tarjeta de Trello | Confirmar la terminación «.si» y dónde vive el DNS de .ai y .si |
| Apagar Blotato | Decidido el 6 dic 2026: se apaga la lógica de Blotato (conectar, publicar, agenda, MIX), no se borra | — |
| Apagar la app de edición y Aurora | Paso aparte, con instantánea final; quitar la protección contra borrado primero | Confirmación del dueño |
| Reverse engineering de perfiles de Skool | Descargar perfiles automáticamente | Herramienta que entrega el dueño |
| Detectar plan mensual / anual | API o reverse engineering | Igual que arriba |
| Login real con código al correo | Reciclar Cognito + SES (OTP) del back actual. «Cerrar sesión» del front hoy solo apaga la sesión local: con el back debe invalidar el token | — |
| Analizador de la ficha | Hoy es por reglas en el front; decidir si sigue así o pasa a IA | — |
| Armar la temporada con RAG (Pinecone) | Clases del Aula + videos embebidos. Handoff: `docs/os-v4/HANDOFF-RAG.md` (también «Pregúntale a la clase» y «Ver clase») | Sesión del dueño · decisiones D1, D3 y D4 del handoff |
| Enlaces de beneficios | Hostinger VPS, Hostinger, Blotato, Namecheap, Club Anual | Enlaces del dueño |
| Contenido de herramientas | Central / Marketing / Automatizaciones | Lista del dueño |
| Apagar el sistema de créditos | ~300 referencias a monedero en `server/*.py`. Decidido el 6 dic 2026: se **apaga**, no se borra, porque tal vez se retome; sus tablas quedan en S3 como punto de evaluación (`MIGRACION-DYNAMO.md`) | — |
| Link de referido | Definir programa y recompensa | Decisión D2 |

**Qué se puede reciclar del back actual** (revisado en el repo):

- Autenticación con Cognito + correos SES (códigos de un solo uso).
- Import del export de Skool: `pipeline/invitaciones.py`, tabla
  `invitaciones_miembros` en `pipeline/db.py`, `worker/invitador.py`.
- Herramientas ya documentadas en `docs/migracion/*.md`: COI, Biblioteca de
  prompts, Pregúntale a la clase, Imagen, Blotato, Constructor y Asistente n8n.

---

## Fase 2 (documentado, no se construye)

- **Miembros** (sección 5 y 7): quién va en tu camino, búsqueda, filtro «solo mi
  camino», sin resultados.
- **Perfil de otro miembro**.
- **Bóveda**.
- **Leaderboard con niveles de Skool**: 30 días, 7 días, histórico, «todavía sin
  puntos», guía de primera vez.
- **Ficha en otros momentos** (sección 7): editar sin regenerar, solo lo que
  falta, falta una cosa clave.

## Fase 3 · Administrador (documentado, no se construye)

> **5 dic 2026:** el lienzo ya va en v6. Lo que se toma de su administrador y los
> ajustes para que empate con la vista de miembro de hoy están en
> [`ADMIN-V6.md`](ADMIN-V6.md) (10 ajustes, 8 cosas nuevas que medir y 3
> decisiones: D-A1 a D-A3).
>
> **7 dic 2026:** el handoff para construirlo (lo que existe, de dónde salen los
> datos, qué se va con Aurora y en qué orden) está en
> [`HANDOFF-ADMIN.md`](HANDOFF-ADMIN.md).

- **12 · Lo que mide y lo que atiende**: Pulso (30 y 7 días), Activación «de que
  entran a que empiezan» (30 y 7 días), Miembros con estados y filtros, Miembro
  con su historia y qué sigue.
- **13 · Mensajes, contenido y beneficios**:
  - Las siete reglas de mensajes: R1 Bienvenida (24 h sin abrir el OS, correo) ·
    R2 Sin roadmap (48 h, correo + aviso) · R3 Sin primer paso (72 h, correo +
    aviso) · R4 Enfriándose (7 días, mensaje en Skool, manual) · R5 En garantía
    sin actividad (<14 días, Skool, manual) · R6 Hito de cuatro pasos (aviso) ·
    R7 Temporada terminada (correo).
  - Mensajes por aprobar, historial, detalle de regla.
  - Contenido: qué clases sirven y cuáles faltan.
  - Beneficios y sesiones: qué se canjea y a qué se asiste.
- **14 · Primer día y vista de coach**: estados vacíos del panel, rol coach
  (miembros, reglas en solo lectura, mensajes por aprobar).
- Notas del prototipo: lo que viene de Skool llega una vez al día; lo del OS, al
  momento. Ingresos y cancelaciones se quedan en Skool. Los mensajes en Skool los
  envía una persona (Skool no permite enviarlos solos).

## Descartado por ahora

- **Sección 8**: ayudas y guías de primera vez con la llama.
- Formulario grande del paso 2 de la ficha.
- Meta a un año y foco de este mes.
- Sistema de créditos en Herramientas.
- «Ya lo construyeron» en el roadmap.

---

## Decisiones abiertas

| # | Pregunta | Propuesta de Claude |
|---|---|---|
| D1 | Miembros estaba en las prioridades de la columna izquierda, pero también en fase 2. | En el menú con «Pronto» y una parada corta en el recorrido que lo anuncia. Si no se quiere, se quita en una línea. |
| D2 | ¿Qué lleva Inicio? | Decidido (3 dic 2026): versión C «Lo que has construido» (siguiente tarea, lo que has construido, pregunta del día, tu nivel en Skool, tareas por hacer). Mi perfil quedó aparte (foto + medallas). Faltan: los números de Skool, las preguntas reales y dónde van los premios. |
| D3 | ¿Dónde van las próximas sesiones? | Decidido (3 dic 2026): aviso abajo a la derecha con hora y liga al evento en Skool (sin tarjeta en Inicio). Faltan las ligas reales de cada evento. |
| D4 | Sección 10 (la temporada en otros momentos). | Fase 1 solo lo que sale gratis del avance: primer día, a la mitad, terminada, «empezar mientras se arma» y versión sencilla. «Un paso sin clase» y «sesión en vivo ahora» → fase 2. |
| D5 | «Tareas por hacer» vs. roadmap: ¿se pisan? | Las tareas son de la comunidad (Skool, WhatsApp, sesión, beneficio); los pasos son del roadmap. Inicio muestra el siguiente paso arriba y las tareas abajo, sin repetir. |
| D6 | Medallas | Vitrina de 6 con niveles bronce → plata → oro → diamante (elegido el 3 dic 2026). Faltan las medallas reales y sus umbrales: hoy hay 6 de muestra. |
