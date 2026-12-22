# Grabaciones en el panel del admin — diseño y handoff

Para la sesión que construye el panel de administrador del OS (`docs/os-v4/HANDOFF-ADMIN.md`).
Escrito el 8-dic-2026 desde la sesión del RAG del Aula; el «Contrato v1» se agregó el 9-dic-2026.

## Qué pidió el dueño

Un botón **Grabaciones** en el panel del admin con dos cosas:

1. **Subir una grabación nueva.** De una sola vez queda en el RAG («Pregúntale a la clase»), en Loom
   y con su post. El post lo hace StickyHive, que ya tienen contratado.
2. **Revisar videos.** Por curso, **Sustituir** o **Eliminar** una clase. Los cursos se cambian
   seguido por otros más actuales.
   - Eliminar: sale del RAG, su liga ya no se entrega y su post se borra.
   - Sustituir: casi lo mismo, pero con un video nuevo que pasa por el mismo flujo.

## Reparto

- **La sesión del admin:**
  - construye la pantalla, las rutas de API del OS, la subida del archivo a S3 y el registro de
    cada operación (en DynamoDB, como el resto del OS);
  - **no llama** a Pinecone, AssemblyAI, Loom ni StickyHive: crea la operación y lee su avance.
- **La sesión del RAG:**
  - construye los pasos (transcribir, trocear, resumir, Pinecone, Loom, post) en `pipeline/`, los
    mismos que usa la herramienta `tools/ingesta_aula.py`;
  - construye el worker que los corre;
  - hoy esos pasos son comandos que el dueño corre en su máquina, todavía no operaciones.
- **Lo que no es de nadie hasta que el dueño decida:** ver «Decisiones abiertas».

## Contrato v1 (aprobado por el dueño el 9-dic-2026)

Escrito por la sesión «Fase 1 y RAG» (`claude/zen-hamilton-2o4fus`) para la sesión de la UI del panel
(`claude/youthful-wright-esyzwj`). **Reemplaza** la forma de «La operación» de más abajo, que fue la
propuesta original del 8-dic: lo acordado después entre las sesiones es que **todo vive en la clase de
`/api/admin/clases`** (`server/clases_admin_api.py`), sin `/api/admin/grabaciones`. El dueño aprobó las
seis decisiones de C6 como se recomiendan («todas como recomiendas, va», 9-dic).

**Avance:**

| Rebanada | Qué | Estado |
|---|---|---|
| G1 | Campos de la clase, familias, las rutas de C3 y sus pruebas (`tests/test_grabaciones.py`) | Hecho en `claude/zen-hamilton-2o4fus`. Sin worker: confirmar `/procesar` y aprobar con texto responden 503 `procesar_apagado` |
| G2 | Pasar las 109 lecciones de `catalogo.json` (+ ligas de `loom.json`) a la tabla, y que «Pregúntale a la clase» lea de ahí | Hecho (#221). El dueño lo corrió en dev el 9 dic: 109 lecciones y 4 familias |
| E1 · familias | «Curso nuevo»: `POST /familias` agrega un curso a una familia (y crea la familia) | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E1 |
| G3a · E2 | El worker: cola SQS + Lambda (solo dev), los pasos sin proveedor nuevo (transcribir, trocear, resumir, RAG, publicar, cambio, ocultar, borrar RAG, redactar el post). Enciende `GRABACIONES_COLA_URL` | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E2 |
| G3b · E2 | `subir_loom` y `retirar_loom` (Loom por el MCP de Atlassian) | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E2 |
| G3c · E2 | `publicar_post` y `borrar_post` (StickyHive por su MCP) | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E2 |
| G4 · E3 | La lección en el Aula (classroom) de Skool: `subir_aula`, publicarla en `publicar`/`cambio` y `retirar_aula` (StickyHive por su MCP) | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E3 |
| G4 · E4 (OS·43.4) | La liga de cada clase es la de su lección de Skool; las ligas `POR-LLENAR` del catálogo llenas (79 de 107) y su página en la tabla | Hecho en `claude/festive-fermat-xdpfl3`, va en la entrega E4 |

**Detalles de G1 que la UI tiene que saber:**
- **`numero` es el lugar dentro del curso.** Al crear una lección se manda `curso` (de `familias`) y
  `numero` (su lugar); sale además como `orden`. Dos cursos pueden tener cada uno su lección 3; una
  clase de S1 (sin curso) sigue con su número global. Dentro de un curso, lugar repetido = 409
  `numero_repetido`.
- **Las clases de S1 no cambian:** sus campos de Grabaciones salen en `null`.
- `post.estado` tiene además `publicando` (aprobado, esperando a StickyHive).
- `GET ""` trae `familias` y `limites.max_bytes_grabacion` (4 GB).
- El historial de `GET /{id}`: `[{accion, por, por_correo, por_nombre, en, …}]`, lo más nuevo primero.
  `accion`: `procesar`, `reintentar`, `aprobar_post`, `omitir_post`, `sustituir`, `retirar`.
- Restaurar una lección retirada la regresa **sin publicar** (sus registros del RAG ya se borraron).

**Detalles de G2 que la UI tiene que saber:**
- Tras el import, la lista trae **las 109 lecciones del Aula** (más las clases de S1). Cada una:
  `curso`, `orden` (= `numero`), `leccion_id` (el id del catálogo, prefijo en Pinecone),
  `origen: "liga"`, `estado: "lista"`, `publicada` (= `visible` del catálogo), `version: 1` y
  `post.estado: "omitido"` (ya existían: no se anuncian). `loom` trae `{ari, url, carpeta,
  visibilidad}` si el video ya está en Loom; si no, `null` y la liga es la del catálogo (hoy muchas
  dicen «POR-LLENAR»: se editan en el admin como cualquier liga).
- Como son de origen «liga», no se procesan (409 `origen_liga`); sí se **retiran** y se **sustituyen**.
- El historial de una importada empieza con `accion: "importar"` (sin `por`); un registro nuevo de
  Loom deja `ligar_loom`.
- «Pregúntale a la clase» lee lecciones y familias de la tabla, con un minuto de caché: retirar u
  ocultar se nota en el siguiente minuto. Mientras la tabla no tenga lecciones (un entorno sin
  import), sigue leyendo el `catalogo.json` de la imagen.
- La herramienta: `python tools/aula_a_tabla.py` (ensayo) y `--confirmar`. Solo escribe en la tabla de
  dev (fijo en el código). Volver a correrla no duplica; actualiza la liga si `loom.json` trae una nueva
  y nunca pisa las familias que ya estén en la tabla.

**«Curso nuevo» (E1): `POST /api/admin/clases/familias`** con `{familia, curso}` → 200 `{familias}`
(la lista entera, ya guardada).
- Si la familia no existe se crea **al final**, sin `primero`. Si el curso ya está en esa familia no se
  cambia nada (mismo 200).
- Los nombres se comparan sin importar mayúsculas ni espacios de más, y se guardan como se
  escribieron la primera vez (sin espacios en las orillas ni dobles).
- 409 `curso_en_otra_familia` con `detail.familia` (dónde está): no se mueve, porque cambiaría la ruta
  de los alumnos.
- 422 `nombre_invalido` si alguno de los dos está vacío, pasa de 80 caracteres o trae controles (el
  mismo código del nombre de archivo, con otro texto).
- No toca Loom: la carpeta del curso nace con el `subir_loom` de su primera lección. Dos admins a la
  vez no se pisan (escritura condicional; se vuelve a leer).

**El worker (G3a, E2) — lo que la UI tiene que saber:**
- **Solo existe en dev** (`grabaciones=True` en `infra/entornos.py`). La API de dev recibe
  `GRABACIONES_COLA_URL`; con ella, confirmar `/procesar` y aprobar con texto ya no responden 503.
- `procesar`, `aprobar` (con texto u omitir) y `retirar` mandan un mensaje a la cola. Si la cola falla,
  el paso que tocaba queda en `error` con un texto fijo, la operación en `error` y (al procesar) la
  clase en `estado: "error"`, así que **Reintentar** funciona igual que con cualquier otra falla.
- Cada paso trae además `inicio` (al empezar) y `fin` (al quedar hecho, en error u omitido). La línea
  `procesada` / `retirada` del historial lleva `por` = el admin que la mandó (y `costo_usd` real).
- El worker avanza paso por paso y guarda tras cada uno (escritura condicional sobre
  `operacion.actualizada`: si un admin cambió la clase en medio, el worker se detiene sin pisar nada).
  Mientras AssemblyAI transcribe, el worker se vuelve a encolar con retraso (60 s) en vez de esperar.
- `operacion.costo.real_usd` se va sumando con lo que de verdad cobró cada proveedor (AssemblyAI,
  OpenAI). Un reintento no vuelve a cobrar un paso que ya quedó `hecho`.
- **El post no tumba la clase:** una falla después de `publicar` deja la clase en línea; solo el post
  (o el paso) queda en `error`.
- La transcripción y el resumen quedan en S3, en `clases/<id>/grabacion/`, por clase: cada versión
  conserva los suyos.

**La lección en el Aula de Skool (G4, E3), por el MCP de StickyHive** (`pipeline/aula_skool.py`).
Decisiones del dueño del 9-dic-2026:
- **Adónde va:** `media/library/aula/skool.json` dice el curso y la sección de Skool de cada curso del
  OS (una sección fija por curso). Excepción: **Vende 24/7 en WhatsApp**, donde la carpeta se elige
  al subir (empresas chicas, empresas grandes o uso personal; sin elegir, la raíz del curso). Un curso
  que no esté en el mapa no se deja procesar (`409 curso_sin_aula`, antes de pagar); si aun así llega
  al worker, la clase queda en `error` («agrégalo al mapa») sin tocar Skool.
- **`subir_aula`** (tras `subir_loom`) crea la lección en **borrador**, al final de su sección, y le
  pone el video de Loom, su duración y el resumen (con sus temas). **`publicar`** (nueva) o **`cambio`**
  (sustituir) la publica, aunque después el post se omita. Nadie ve una lección sin video.
- **Sustituir** le cambia el video y el título a la **misma** página de la vieja (conserva su liga y
  sus comentarios); si esa página es de las importadas del catálogo (`aula.importada`, OS·43.4: la
  escribió el dueño a mano), **solo** le cambia el video y la duración, no el título ni el texto. Si
  la vieja no tenía página (es de antes de G4), crea una y la publica en `cambio`. El video viejo se hace privado en Loom después (`retirar_loom`), cuando la página ya tiene
  el nuevo.
- **Retirar** la **despublica** (`retirar_aula`, antes de `retirar_loom`); no la borra, así que se
  puede deshacer en Skool. Si el OS no creó la página (las lecciones de antes de G4), el API omite el
  paso: esa se despublica a mano. Restaurar una lección **no** la vuelve a publicar en Skool.
- La clase lleva `aula: {pagina, curso_id, seccion, url, estado}` (`estado`: `borrador`,
  `publicada` o `despublicada`; además `publicada_en` / `despublicada_en`) y `seccion` (la carpeta
  elegida al subir, o `null`). `url` es la liga a la lección dentro del Aula.
- Si Skool deja la escritura en cola, el paso pregunta por ESE trabajo cada 30 s (nunca la pide otra
  vez: no quedan dos páginas); a los ~10 min avisa «Skool no confirmó» y Reintentar sigue preguntando
  por el mismo.
- Textos fijos de error: falta la clave de StickyHive, StickyHive no dejó entrar, el curso no tiene
  lugar en el Aula, StickyHive no pudo guardar la lección, Skool no confirmó en 10 minutos, y no se
  pudo despublicar («despublícala a mano en Skool»). `subir_aula`/`publicar`/`cambio` dejan la clase en
  `error` (no sale en línea); `retirar_aula` solo la operación.
- **Ojo: en dev la lección sale en el Aula de Skool DE VERDAD**, como el post.
- Sin costo nuevo: StickyHive ya está en «sin precio confirmado».
- Claves: la misma `STICKYHIVE_API_KEY` del post (no necesita `STICKYHIVE_ESPACIO`).
- **La liga de la clase es la de su lección de Skool** (OS·43.4, E4): es lo que ve el alumno en prod.
  `publicar` / `cambio` ponen `liga` = `aula.url`; sin página (no debería pasar: el curso tiene que
  estar en el mapa), la de Loom. El post enlaza a la lección de Skool. Loom sigue en `loom`.
- **Las lecciones importadas del catálogo** (OS·43.4, E4): `catalogo.json` trae en `url` la liga de
  la lección de Skool de cada una (el dueño confirmó cada pareja viendo los dos videos el 10-dic).
  `tools/aula_a_tabla.py` pone esa liga y `aula: {pagina, curso_id, url, estado: publicada,
  importada: true}`; volver a correrla las actualiza (historial `ligar_skool`). Con eso, retirar
  despublica esa página y sustituir le cambia el video. Las que siguen en `POR-LLENAR` (no están en
  Skool o faltan) se quedan con la liga de Loom.
- El formato de la liga (`…/classroom/<curso>?md=<página>`) ya está confirmado (el dueño la abrió el
  10-dic). **Por confirmar en la primera corrida real:** con qué llave devuelve `create_course_page`
  el id de la página y que Skool acepte la liga de Loom como video.
- Cambiar el título de una lección ya publicada (PATCH) **no** lo cambia en Skool todavía.

**El post en Skool (G3c, E2), por el MCP de StickyHive:**
- Al aprobar con texto, `publicar_post` crea el post en StickyHive (título = la primera línea del
  texto; cuerpo = lo demás) en el espacio de Skool de `STICKYHIVE_ESPACIO`, pide publicarlo ya y
  pregunta cada 30 s hasta que sale. Entonces `post` queda `{estado: "publicado", liga, uid,
  publicado_en}`. `liga` puede venir en `null` si StickyHive no la da: el post sí salió.
- Si StickyHive dice que falló, o no lo confirma en ~20 min, el post queda en `error` (la clase sigue
  en línea). Un reintento usa el mismo post: nunca se crean dos.
- `borrar_post` (al retirar, sobre la misma clase; al sustituir, sobre la vieja) lo borra en
  StickyHive y anota `post.borrado_en`. Sin post no hace nada; un post con liga pero sin `uid` (no lo
  publicó el OS) deja el paso en error con el texto «bórralo a mano en Skool».
- **Ojo: en dev el post sale en la comunidad de Skool DE VERDAD** (no hay un Skool de pruebas). Para
  probar, pon en `STICKYHIVE_ESPACIO` un espacio que solo veas tú, u omite el post.
- Claves: `STICKYHIVE_API_KEY` y `STICKYHIVE_ESPACIO` (el uid del espacio; no es secreto) en el
  parámetro de SSM del entorno.
- **Por confirmar en la primera corrida real:** con qué llave devuelve StickyHive el uid y la liga
  del post, y si `delete_scheduled_post` quita de Skool un post ya publicado (su descripción habla de
  posts programados). Si no lo quita, el paso tendrá que avisar para borrarlo a mano.
- Hoy no hay ruta para volver a aprobar un post en `error` ni para reintentar un retiro que falló
  (el reintento de arriba es el de la operación): queda propuesto para después.

**Loom en el worker (G3b, E2):**
- `subir_loom` baja el video de S3 a la Lambda y lo sube a Loom por el MCP de Atlassian (el mismo
  camino que `tools/ingesta_aula.py subir-loom`), en la carpeta del curso (la crea la primera lección
  del curso), **`PUBLIC`** (C-D5) y con el título «Curso · orden. Título». Deja en la clase
  `loom: {ari, url, carpeta, visibilidad}` y la liga de la clase pasa a ser la de Loom.
- Si Loom falla después de publicar, Reintentar no vuelve a subir: sigue desde lo que faltó.
- `retirar_loom` (al retirar, sobre la misma clase; al sustituir, sobre la vieja) deja el video
  **privado** (`OWNER`) y lo mueve a la carpeta «Retiradas» (C-D4), que se crea la primera vez.
  En `loom` quedan además `retirada: true`, `retiradas` (la carpeta) y `mover_pendiente`: si Loom no
  dejó moverlo, el video ya quedó privado pero sigue en la carpeta de su curso (`mover_pendiente:
  true`). Si una clase nunca estuvo en Loom, el paso no hace nada.
- Restaurar una lección retirada **no** la vuelve pública en Loom: eso se hace a mano.
- Textos fijos de error: faltan las claves de Loom, Loom no dejó entrar con la clave, Loom no acepta el
  video (formato, tamaño o duración) y Loom no respondió como se esperaba.
- Claves: `ATLASSIAN_EMAIL`, `ATLASSIAN_API_TOKEN` y `LOOM_SITIO` en el parámetro de SSM del entorno
  (los mismos nombres que el `.env` de la herramienta de consola).
- **Por confirmar en la primera corrida real:** los nombres de entrada de `moveLoomObjectToFolder`
  (se mandan `identifier` y `folderId`, como en las otras herramientas). Si no son, el video queda
  privado con `mover_pendiente: true` y el log lo dice.

### C0. La idea en una línea

Una **clase** de S1 pasa a ser **una lección del Aula**: lo que hoy está en `catalogo.json` vive en la
tabla `clases` de DynamoDB. Subir, procesar, aprobar el post, sustituir y retirar son cambios a esa
clase; el worker los avanza y la pantalla solo lee la clase.

### C1. Campos nuevos de la clase (lo que ve la web en `_publica`)

Se suman a los de hoy (`id`, `titulo`, `resumen`, `grabada_en`, `origen`, `nombre_original`, `liga`,
`bytes`, `duracion_s`, `estado`, `error`, `publicada`, `indice`, `creado`, `actualizado`,
`archivada_en`):

```json
{
  "leccion_id": "vende-wpp-17",
  "curso": "Vende 24/7 en WhatsApp",
  "familia": "Automatizaciones",
  "orden": 17,
  "loom": {"url": "https://www.loom.com/share/…", "visibilidad": "PUBLIC"},
  "version": 2,
  "sustituye": null,
  "post": {"estado": "por_aprobar", "texto": "…", "liga": null},
  "seccion": null,
  "aula": {"pagina": "…", "curso_id": "…", "seccion": "…", "url": "https://www.skool.com/…", "estado": "publicada"},
  "operacion": {
    "tipo": "nueva",
    "estado": "en_curso",
    "pasos": [
      {"paso": "transcribir", "estado": "hecho",     "error": null, "intentos": 1},
      {"paso": "trocear",     "estado": "hecho",     "error": null, "intentos": 1},
      {"paso": "resumir",     "estado": "en_curso",  "error": null, "intentos": 1},
      {"paso": "subir_rag",   "estado": "pendiente", "error": null, "intentos": 0},
      {"paso": "subir_loom",  "estado": "pendiente", "error": null, "intentos": 0},
      {"paso": "publicar",    "estado": "pendiente", "error": null, "intentos": 0},
      {"paso": "redactar_post","estado": "pendiente","error": null, "intentos": 0}
    ],
    "costo": {"estimado_usd": 0.31, "visto_usd": 0.31, "sin_precio": ["pinecone"]},
    "creada_por": "<correo del admin>", "creada": "2026-12-09T20:00:00Z",
    "actualizada": "2026-12-09T20:03:10Z"
  }
}
```

- `leccion_id`: el prefijo de sus registros en Pinecone. Estable y **nunca se vuelve a usar**. Las 109
  lecciones de hoy conservan el suyo (`blotato-01`…); las nuevas lo recibe del servidor.
- `curso` y `familia` salen de la lista de `familias` (la del catálogo, ahora en la tabla). `orden` es la
  posición dentro del curso y **reemplaza a `numero`** como lo que se edita (C2).
- `paso` (hoy siempre `null`) queda como el nombre del paso en curso, para la tarjeta compacta.
- `operacion` es **la última**; el historial (quién, qué, cuándo, resultado) sale en `GET /{id}` como
  `historial` (filas `OP#<fecha>` de la misma clase). Ni URLs firmadas, ni ARNs, ni textos de error de
  un proveedor: `error` es un texto fijo para la persona.
- Estados de un paso: `pendiente | en_curso | hecho | error | omitido`.
- `post.estado`: `sin_redactar | por_aprobar | publicando | publicado | omitido | error`.
- Montos: **siempre de `tools/pricing.json`**. `sin_precio` lista lo que no tiene tarifa (hoy Pinecone y
  StickyHive); la pantalla dice «sin precio confirmado», nunca un cero.

### C2. Estados de la clase (los 6 de S1, sin estados nuevos)

```
borrador → subiendo → subido ──(POST /procesar, confirmado)──→ procesando ──→ lista
                                          ↑                        │
                                          └──(Reintentar)── error ←┘
lista + archivada_en  = retirada
```

- **En línea** = `estado == "lista"` y `publicada` y sin `archivada_en`. El paso `publicar` es el que
  pone `publicada = true`: desde ahí la clase sale en «Pregúntale a la clase».
- **El post no bloquea la clase.** `redactar_post` corre después de `publicar` y deja
  `post.estado = "por_aprobar"`. La clase ya está `lista`; la tarjeta la marca **incompleta** hasta que
  el post se publique u omita. Así una falla de StickyHive no tira una clase que ya sirve.
- `error`: `operacion.pasos` dice cuál falló y por qué. Reintentar es otro `POST /procesar`: sigue desde
  el paso que falló y no vuelve a pagar lo hecho (cada paso es idempotente y anota lo que produjo).

### C3. Rutas nuevas (todas bajo el router de hoy, con su `_exigir_admin`)

| Ruta | Cuerpo | Qué hace | Responde |
|---|---|---|---|
| `POST /{id}/procesar` | `{"confirmar": false}` | **Ensayo**: no cambia nada | `200 {"clase", "costo": {"estimado_usd", "partidas": [{"concepto", "usd"}], "sin_precio"}}` |
| `POST /{id}/procesar` | `{"confirmar": true, "costo_visto_usd": 0.31}` | `subido` o `error` → `procesando` y encola | `202 {"clase"}`. Si el costo ya no es el que se vio: `409 costo_cambio` con el nuevo |
| `POST /{id}/aprobar` | `{"texto": "…"}` o `{"omitir": true}` | Guarda el texto editado y publica el post, u omite el post | `202 {"clase"}` (`post.estado` pasa a `publicado` cuando StickyHive conteste) |
| `POST /{id}/sustituir` | `{"clave": "<uuid>", "titulo": "…"?}` | Crea una clase **nueva** en `borrador` con `sustituye = id`, mismo curso y orden. Sigue el flujo de siempre (`/subida`, `/confirmar`, `/medir`, `/procesar`); la vieja sigue en línea hasta el paso `cambio` | `201 {"clase"}` (la nueva) |
| `POST /{id}/retirar` | `{"titulo": "<el título exacto>"}` | Confirmación fuerte. Oculta **al momento** y encola `retirar_aula`, `borrar_rag`, `borrar_post`, `retirar_loom` | `202 {"clase"}`. Título distinto: `422 titulo_no_coincide` |
| `GET /{id}` | — | Una clase con `historial` | `200 {"clase", "historial": [...]}` |

- `GET ""` agrega `familias` (la lista ordenada con sus cursos), para agrupar «Revisar» y para el
  selector de curso de «Subir».
- G4: `GET ""` agrega `secciones_aula: {curso: [{id, titulo}]}`, solo con los cursos donde la carpeta
  del Aula se elige al subir (hoy, Vende 24/7). `POST ""` acepta `seccion` (uno de esos `id`; `null` =
  la raíz); en otro curso, o con un id que no está, `422 seccion_invalida`. La sustituta hereda la de
  la vieja. `/procesar` (ensayo y confirmación) responde `409 curso_sin_aula` si el curso no está en el
  mapa (un «Curso nuevo» todavía sin lugar en Skool), antes de pagar nada.
- `DELETE /{id}` (archivar) y `/restaurar` se quedan como hoy para clases sin publicar. En una clase
  publicada, `DELETE` responde `409 usa_retirar`.
- Errores nuevos del catálogo (`server/clases_admin_api.py`, `ERRORES`): `curso_invalido` (422),
  `no_es_leccion` (409), `sin_duracion` (409: mide el video primero), `video_grande` (409: más de 4 GB),
  `costo_cambio` (409, trae `costo`), `procesar_apagado` (503: no hay worker en el entorno),
  `post_no_pendiente` (409), `texto_invalido` (422), `usa_retirar` (409), `titulo_no_coincide` (422),
  `no_publicada` (409), `ya_se_sustituye` (409, trae `sustituta`), `seccion_invalida` (422, G4), `curso_sin_aula` (409, G4). Sin
  DynamoDB: 503 `no_nube`.

### C4. La subida no cambia

`/subida` sigue con UN `PUT` firmado (hasta 5 GB, el tope de S3 para una parte). Loom acepta hasta 4 GB,
así que el límite de las grabaciones baja a **4 GB** en `limites()` (la web lo lee de ahí). Multipart
queda para después si un video real lo necesita.

### C5. Pasos del worker, por tipo

| Tipo | Pasos, en orden |
|---|---|
| `nueva` | `transcribir` · `trocear` · `resumir` · `subir_rag` · `subir_loom` · `subir_aula` · `publicar` · `redactar_post` → (aprobar) → `publicar_post` |
| `sustituir` (en la clase nueva) | `transcribir` · `trocear` · `resumir` · `subir_loom` · `subir_aula` (el video nuevo en la página de la vieja) · `cambio` (oculta la vieja, sube los trozos con su `leccion_id`, borra sobrantes, publica la nueva y archiva la vieja: unos segundos fuera de la búsqueda) · `retirar_loom` (de la vieja) · `borrar_post` (de la vieja) · `redactar_post` → (aprobar) → `publicar_post` |
| `retirar` | `ocultar` (ya hecho al responder) · `retirar_aula` · `borrar_rag` · `borrar_post` · `retirar_loom` |

Cada llamada con costo anota `costos.sumar("grabaciones", <sub del admin>, usd)`.

### C6. Decisiones del dueño (aprobadas el 9-dic-2026, todas como se recomiendan)

| # | Pregunta | Recomendación |
|---|---|---|
| C-D1 | ¿El catálogo del Aula pasa a la tabla `clases` (una sola fuente), con un import de las 109 lecciones de `catalogo.json` + las ligas de `loom.json`? | **Sí.** La herramienta de consola lee o exporta el JSON desde la tabla. Es la decisión 1 de abajo |
| C-D2 | ¿La clase sale en «Pregúntale a la clase» antes de aprobar el post? | **Sí** (C2) |
| C-D3 | ¿Quién redacta el post? | **Nosotros**, con el resumen que ya hace `resumir` (gpt-5-mini); StickyHive solo publica y borra. Siempre lo aprueba el admin |
| C-D4 | Loom al retirar o sustituir | **Privado + carpeta «Retiradas»** (se puede deshacer). Loom no tiene herramienta para borrar |
| C-D5 | Visibilidad de las clases nuevas en Loom | `PUBLIC` si se van a ver desde Skool; si no, `WORKSPACE` |
| C-D6 | ¿Sustituir siempre en el mismo lugar? ¿Solo admin? | **Sí y sí**. Mover de lugar es editar `orden` después |

## Cómo está hoy (para no romperlo)

- **Catálogo:** `media/library/aula/catalogo.json`, en git.
  - Trae una fila por lección: `id`, `curso`, `orden`, `titulo`, `url`, `modulo`, `archivo`,
    `visible`, etc.
  - Arriba trae `familias`, el orden en que se recorre el Aula: Fundamentos primero y las demás
    familias sin orden fijo (decisión 8 de `docs/AULA-RAG.md`).
- **El `id` de una lección es el prefijo de sus registros en Pinecone:**
  - `<id>#v#<n>` es lo dicho;
  - `<id>#t#<n>` es el texto escrito;
  - `<id>#r#0` es el resumen.
  - Es estable y **nunca se vuelve a usar**.
- **Pinecone solo guarda texto, lección y minutos.** La liga, el título y el curso salen del
  catálogo al responder.
- **La búsqueda filtra por la lista de lecciones visibles del catálogo:** con `visible: false` una
  lección sale de la búsqueda al instante, sin tocar Pinecone.
- **Subir a Pinecone reemplaza:** primero suben los trozos nuevos y después se borran los sobrantes
  de esa lección.
- **Loom:**
  - va por el servidor MCP de Atlassian, con un token de API;
  - los pasos son `createLoomObjectUpload`, el `PUT` a S3, `publishLoomObject` y luego la
    visibilidad y el título;
  - hay una carpeta por curso;
  - lo subido se anota en `loom.json`.
- **Todo corre en la máquina del dueño,** porque los videos viven en su OneDrive. **Con el panel
  eso cambia:** el admin sube el archivo desde el navegador.
- **Para ver todos los videos de un entorno** (desde el 22-dic-2026), se usa
  `python tools/listar_videos.py --entorno prod`, que solo lee la tabla `clases`.
  - Muestra cada clase con su estado (en línea, oculta, en proceso, error o retirada) y de
    dónde es su liga (Skool, Loom o «por llenar»).
  - Con `--csv` o `--md`, guarda la lista completa con las ligas en una hoja o en un documento.

## La operación: la frontera entre los dos lados (propuesta original del 8-dic; la reemplaza el «Contrato v1»)

Cada clic de Subir, Sustituir o Eliminar crea **una operación**. El panel la crea y la enseña; el
worker la avanza. Esta es la forma que proponemos para el registro:

```json
{
  "op_id": "op_…",
  "tipo": "nueva | sustituir | eliminar",
  "leccion_id": "vende-wpp-17",
  "pide": {"curso": "…", "titulo": "…", "orden": 17, "archivo_s3": "clases/…"},
  "estado": "borrador | en_curso | esperando_aprobacion | hecha | error | cancelada",
  "pasos": [{"paso": "transcribir", "estado": "pendiente | en_curso | hecho | error | omitido",
             "salida": {}, "error": null, "intentos": 0}],
  "costo_estimado_usd": 0.0,
  "post": {"texto": "…", "liga": null},
  "creada_por": "<id del admin>", "creada": "…", "actualizada": "…"
}
```

Reglas:

- **Cada paso es idempotente y anota lo que produjo.** «Reintentar» sigue desde el paso que falló
  y no vuelve a pagar lo que ya se hizo (así funcionan hoy `transcribir` y `subir-loom`).
- **Nada que cueste corre sin que el admin vea antes el costo y confirme.**
  - El costo sale de `tools/pricing.json` y nunca se escribe en el código: AssemblyAI por hora de
    video y el resumen por tokens.
  - Pinecone todavía dice «sin precio confirmado».
  - Se escribe en dólares («$0.26 dólares por hora»), nunca en «centavos».
- **Nada público, como el post, sale sin que el admin apruebe el texto.**

## Los tres flujos

### Subir nueva

1. **El admin llena:**
   - el curso, de la lista del catálogo agrupada por familia;
   - el título;
   - la posición (por omisión, al final del curso);
   - el archivo.
2. **El navegador sube directo a S3** con una URL firmada en partes (multipart), porque los videos
   pesan cientos de MB. Prefijo sugerido: `clases/<leccion_id>/<op_id>.<ext>`.
3. **El costo:** con la duración del video, el panel enseña el costo estimado y el admin confirma.
4. **El worker corre estos pasos:**
   1. `reservar_leccion`: da de alta la lección en el catálogo con `visible: false` y un id nuevo.
   2. `transcribir`: AssemblyAI lee el video desde la URL firmada de S3, sin descargarlo.
   3. `trocear`, `resumir` y `subir_rag`; la lección sigue oculta.
   4. `subir_loom`: del S3 al S3 de Loom, en la carpeta del curso.
   5. `publicar_leccion`: pone la liga de Loom en el catálogo y `visible: true`. Desde aquí la
      clase sale en «Pregúntale a la clase».
   6. `redactar_post`: propone el texto, con StickyHive o con nuestro resumen (ver «Decisiones
      abiertas»).
5. **Estado `esperando_aprobacion`:** el admin revisa y edita el texto y lo aprueba. Entonces corre
   `publicar_post`.

### Eliminar

1. **Confirmación fuerte:** el panel enseña la lista de lo que va a pasar y pide escribir el título
   de la clase.
2. **El worker corre estos pasos:**
   1. `ocultar`: `visible: false`. Es inmediato: la clase sale de la búsqueda y su liga ya no se
      entrega, aunque los demás pasos tarden o fallen.
   2. `borrar_rag`: borra todos los registros con el prefijo `<id>#`.
   3. `borrar_post`.
   4. `retirar_loom` (ver «Decisiones abiertas»).
   5. `marcar_retirada`: la fila se queda en el catálogo con la fecha, como historial.
3. **Lo que se guarda:** el id no se vuelve a usar, y la transcripción y el resumen se quedan.
   Así **restaurar** saldría barato: volver a subir sin transcribir ni resumir.

### Sustituir

Por omisión, la clase nueva ocupa el mismo lugar: mismo `id`, curso y posición. El título se puede
cambiar.

1. **El admin** elige la clase, sube el video nuevo y confirma el costo.
2. **El worker corre estos pasos:**
   1. `transcribir`, `trocear`, `resumir` y `subir_loom` del video nuevo. Mientras tanto, la
      versión vieja sigue en línea.
   2. `cambio`: el único momento en que la clase sale de la búsqueda, unos segundos. Se oculta, se
      suben los trozos nuevos con las mismas claves, se borran los sobrantes, se pone la liga nueva
      y se vuelve a mostrar.
   3. `retirar_loom` y `borrar_post` del video viejo.
   4. `redactar_post`, la aprobación del admin y `publicar_post`.
3. **La lección guarda su versión** (`version: 2`) y su historial: qué video, cuándo y quién.

Para cambiar un curso entero por otro: eliminar las clases viejas y subir las nuevas, que son
varias operaciones. Una acción «por curso» puede venir después.

## Lo que el panel muestra en «Revisar»

- **Agrupado** por familia, luego curso, luego lección, en el mismo orden de `familias` del
  catálogo.
- **Por lección:**
  - su estado: `procesando`, `en línea`, `incompleta` (por ejemplo, sin post) o `retirada`;
  - si está en el RAG, su liga de Loom, su post y su versión;
  - los botones Sustituir y Eliminar.
- **Por operación:** sus pasos con su estado; si falla, en qué paso, por qué y el botón
  Reintentar.
- **Historial:** quién hizo qué y cuándo.

## Lo que construye la sesión del RAG (la lógica extra)

1. **`pipeline/aula_grabaciones.py`:** los pasos como funciones que no imprimen nada y que llevan el
   diario de la operación. Hoy esa lógica vive en los `cmd_*` de `tools/ingesta_aula.py`; la
   herramienta pasa a usar estas funciones.
2. **Comandos para el dueño,** con ensayo y `--confirmar`:
   - `eliminar <id>`;
   - `sustituir <id> --video <archivo>`;
   - `nueva --curso … --titulo … --video …`.
3. **Transcripción por versión:** hoy se guarda una por lección y no se vuelve a pagar si ya
   existe. Para sustituir hay que guardar la vieja aparte.
4. **El worker en AWS,** porque el archivo ya no está en el OneDrive del dueño. Lo que
   recomendamos:
   - Step Functions con un paso por función;
   - la espera de AssemblyAI con su webhook;
   - la subida a Loom de S3 a S3, sin pasar por el navegador.
5. **Las claves del worker en SSM:** AssemblyAI, OpenAI, Pinecone, el token de Atlassian (con
   permisos de Loom) y StickyHive. Nunca en el navegador ni en el chat.

## Decisiones abiertas (las toma el dueño; no las inventes)

1. **Dónde vive el catálogo cuando lo edita el panel.** Hoy es un JSON en git que edita el dueño.
   - Recomendación: una tabla de DynamoDB como fuente, de la que la herramienta lea o exporte el
     JSON.
   - Se decide antes de construir, porque lo usan las dos sesiones.
2. **StickyHive.**
   - **Actualizado el 9-dic:** el dueño ya lo contrató (plan mensual). Tiene MCP
     (`https://stickyhive.ai/mcp/`) y REST (`https://stickyhive.ai/api/v1/`, clave Bearer), y el dueño
     decidió usarlo para crear, publicar y borrar los posts de las grabaciones. Falta confirmar en su
     documentación los nombres exactos de esas llamadas (desde la nube no se llega a ella) y cargar
     su clave en SSM.
   - También si el texto lo genera StickyHive o se le manda hecho (recomendación en C-D3).
   - Si no hay API, el panel enseña el texto para copiar y un campo para pegar la liga del post.
     Borrar el post sería un aviso para hacerlo a mano.
3. **Loom al eliminar o sustituir.**
   - Las herramientas de Loom que conocemos del MCP de Atlassian no traen una para borrar.
   - Recomendación: dejar el video privado y moverlo a una carpeta «Retiradas», que se puede
     deshacer.
   - La otra opción es que el admin lo borre a mano.
4. **El post:** ¿siempre lo aprueba el admin? Se recomienda que sí.
5. **Sustituir:** ¿siempre en el mismo lugar del curso, o la clase nueva puede cambiar de posición?
6. **Meter una clase en medio de un curso:**
   - Hay que renumerar las siguientes.
   - El número va en el encabezado de cada trozo, así que se vuelven a subir esas lecciones.
   - Es barato: no se transcribe ni se resume de nuevo.
7. **Quién puede hacerlo:** solo el rol admin. ¿El coach no?

## Lo que no cambia

- **El contrato de R4** («Pregúntale a la clase»). `ruta` ahora trae `familia` por lección
  (decisión 8 de `docs/AULA-RAG.md`).
- **Las decisiones del RAG** (`docs/AULA-RAG.md`):
  - el corte va antes de reordenar;
  - el resumen nunca se muestra como prueba;
  - la liga no entra a Pinecone.
