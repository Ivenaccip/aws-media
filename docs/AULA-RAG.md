# RAG del Aula — lo construido y en qué se aparta del handoff

Para seguir en otro chat: `docs/AULA-RAG-HANDOFF.md`.
Para darle el contexto a otra sesión que no lo construye (RAG + Loom): `docs/AULA-CONTEXTO.md`.

Base: `docs/os-v4/HANDOFF-RAG.md` (rama `claude/zen-hamilton-2o4fus`, 3-dic-2026). Esto es la
rebanada de ingesta, con los videos como camino principal (la mayoría del corpus son videos,
unas 30 horas en la carpeta de OneDrive del dueño).

## El flujo (en la máquina del dueño)

```
catálogo  →  transcribir (AssemblyAI)  →  trocear  →  resumir (OpenAI)  →  subir (Pinecone)  →  buscar / evaluar
```

Aparte, `subir-loom` sube los videos a Loom (ver la decisión 7); no depende de los demás pasos.

Todo con `python tools/ingesta_aula.py <paso>`; el docstring de la herramienta trae los comandos.
Lo que cuesta (`transcribir`, `resumir`, `subir`, `crear-indice`) es ensayo sin `--confirmar`.
`resumir` es opcional: sin él, los trozos suben sin contexto.

| Pieza | Archivo |
|---|---|
| Catálogo y validador | `pipeline/aula_catalogo.py`, `media/library/aula/catalogo.json` (ejemplo: `catalogo.ejemplo.json`) |
| Borrador del catálogo desde los nombres de los videos | `pipeline/aula_borrador.py` → `media/library/aula/catalogo.borrador.json` (fuera de git) |
| AssemblyAI para búsqueda | `pipeline/transcripcion.py` |
| Troceo por tiempo | `pipeline/aula_trozos.py` |
| Resumen y contexto por lección (gpt-6-luna) | `pipeline/aula_resumen.py`, `media/library/aula/resumenes/<id>.json` (fuera de git) |
| Preguntas de prueba | `media/library/aula/preguntas.json` |
| Interfaz `buscar()` y motor falso | `pipeline/buscador.py` |
| Motor Pinecone (único que importa `pinecone`) | `pipeline/buscador_pinecone.py` |
| Herramienta | `tools/ingesta_aula.py` |
| Términos clave | `media/library/aula/terminos.txt` |
| Subida a Loom (MCP de Atlassian) | `pipeline/aula_loom.py`; `media/library/aula/loom-lista.txt` y `loom.json` (fuera de git) |
| Ruta en el curso (qué sale y en qué orden se muestra) | `pipeline/buscador.py` (`ruta_por_curso`), orden en `pipeline/aula_catalogo.py` (`orden_de_lecciones`, `anterior`) |
| Pruebas (cero red) | `tests/test_aula_rag.py`, `tests/test_aula_borrador.py`, `tests/test_aula_loom.py` |

## Decisiones que cambian el handoff

1. **Se transcribe en la máquina del dueño, no con un worker en la nube.** Los videos ya están en
   su OneDrive y las claves en su `.env`. Subir 30 h a `clases/` en S3 solo para transcribir no
   hace falta mientras «Ver clase» ligue a la plataforma. Por eso el catálogo usa `archivo` (ruta
   dentro de la carpeta de videos) y no `clase_id`. `pipeline/transcripcion.py` no tiene bucles de
   espera, así que un worker futuro lo puede reusar.
2. **La liga, el título y el curso no entran a Pinecone** (§3.3 los metía). El registro solo trae
   `_id`, `texto`, `leccion_id`, `tipo`, `inicio_s`, `fin_s` y `version_corpus`. La liga sale del
   catálogo al responder: pasar de Skool a Loom (lo que piensa el dueño) es editar el catálogo, sin
   volver a subir. El filtro por curso y visibilidad se arma como lista de `leccion_id`.
3. **Índice con esquema, no el «legacy».** El SDK fijado (`pinecone==10.3.0`) llama «legacy Records
   API» a `create_index_for_model` + `upsert_records`. Se usa el índice con esquema: un campo
   `texto` con embedding integrado `llama-text-embed-v2`, AWS us-east-1. La búsqueda de documentos
   no trae rerank integrado: `bge-reranker-v2-m3` va en una segunda llamada (`pc.inference.rerank`).
4. **Transcripción para buscar, no para cortar:** español fijo, sin muletillas ni arranques en
   falso, jerga en inglés tal cual. `tools/transcribe.py` (el de edición) no se tocó.
5. **Subir reemplaza en este orden:** primero los trozos nuevos y después se borran los sobrantes
   de esa lección (por prefijo `<id>#`). Pinecone borra en segundo plano; al revés, un borrado
   tardío podría alcanzar a un trozo recién subido con la misma clave.

6. **Resumen y contexto con gpt-6-luna (antes gpt-5-mini), una llamada por lección (sin Batch API).** La llamada
   devuelve el resumen, los temas y una línea de contexto por trozo. La línea se embebe entre el
   encabezado y lo dicho (la técnica que Anthropic llamó «Contextual Retrieval»), y el resumen
   sube como un registro más (`<id>#r#0`). Así se cubren las preguntas sobre una clase entera, que
   los trozos de un minuto contestan mal, y lo hablado («estas cositas en azul») queda nombrado
   como lo buscaría un alumno. El contexto y el resumen nunca se muestran como prueba: el
   fragmento que se ve es lo que se dijo. Cada contexto va amarrado a la huella de su trozo; si
   el troceo cambia, el resumen se ignora hasta volver a correr `resumir`. Estimado con la tarifa
   de `tools/pricing.json`: menos de $0.01 dólares por una clase de 20 minutos. La Batch API
   ahorraría centavos a cambio de hasta 24 h de espera.

7. **Las clases suben a Loom por el servidor MCP de Atlassian.** Loom no tiene API REST abierta y
   sus SDK no suben archivos que ya existen. Lo único documentado es el MCP de Atlassian
   (`https://mcp.atlassian.com/v2/mcp`): `createLoomObjectUpload` da una receta (S3 con
   credenciales temporales), se manda el archivo con un `PUT` firmado SigV4 y `publishLoomObject`
   lo publica. El script habla con el servidor sin Claude, con un token de API de Atlassian que
   el admin tiene que activar. Detalles que costaron: la hora del `keyPath` trae dos puntos y la
   firma los quiere como `%3A`; los videos son QuickTime con extensión `.mp4` y se declaran como
   `video/quicktime`; la visibilidad con la que nace un video no se puede leer, así que se fija
   (privado por omisión) justo después de publicar. El ensayo no abre los videos: con OneDrive «a
   petición» los descargaría. Qué se sube lo decide el dueño en una lista
   (`media/library/aula/loom-lista.txt`, un video por línea; `--crear-lista` la escribe con todos
   para que borre los que no van, y `--excluir "Carpeta"…` deja comentadas carpetas enteras, sin
   distinguir acentos ni mayúsculas; si una no existe no escribe nada y enseña las que hay). Un
   video que no está en el catálogo saca curso y título del nombre, como `catalogo-borrador`; una
   línea que no se encuentra frena la subida entera. **La misma lista manda en el RAG:**
   `catalogo-borrador --lista` solo propone lecciones de los videos de la lista (las que ya están en
   el catálogo se quedan, con aviso si no están en la lista).

8. **La búsqueda se lee como un recorrido del curso** (8-dic-2026). Antes salía un trozo por
   lección, ordenado solo por puntaje: lecciones en desorden (5, 2, 7…) y cada una en un minuto
   suelto. Ahora se separa *qué sale* de *en qué orden se muestra*:
   - **Qué sale** lo decide el rerank, con un corte mínimo (`buscador.CORTE`, hoy 0.3, provisional
     hasta R7; se cambia con `--corte`). El corte se aplica ANTES de reordenar: si no, ordenar por
     curso subiría basura a la cabeza. Está pensado para el puntaje del rerank; con `--rerank 0` el
     puntaje es de similitud y la herramienta lo avisa.
   - **Respuesta directa:** la lección de más puntaje, primero y aparte, como antes. Si ni esa pasa
     el corte, no hay ruta: «Ninguna lección pasó el corte» y lo más parecido, para calibrar.
   - **Ruta en el curso** (`buscador.ruta_por_curso`): las lecciones que pasaron el corte en el
     orden del Aula: familia → curso → módulo → `orden`. Dentro de cada lección, sus trozos que pasaron en
     orden de tiempo; los contiguos o encimados (a menos de 30 s) se funden en un tramo
     «12:40–18:10»; a lo más 3 tramos por lección (los de más puntaje). El resumen nunca es un
     tramo: si la lección pasó solo por su resumen, el minuto sale de su mejor trozo, como en la
     respuesta directa. `mejor_por_leccion` no cambió.
   - **Orden de los cursos: familias** (dichas por el dueño el 8-dic). Campo opcional
     `"familias"` en `catalogo.json`, junto a `"lecciones"`:

     ```json
     "familias": [
       {"nombre": "Academia de Fundamentos", "primero": true, "cursos": ["Prompting", "Flash Básico"]},
       {"nombre": "Claude", "cursos": ["Claude 101", "Claude Chrome", "Claude Cowork"]},
       {"nombre": "Marketing", "cursos": ["Marketing v2.0", "Marketing y Creación de Contenido con IA", "Blotato"]},
       {"nombre": "Automatizaciones", "cursos": ["Vende 24/7 en WhatsApp"]}
     ]
     ```

     El Aula está pensada así: primero la Academia de Fundamentos; después cualquiera de los demás
     cursos, que vienen por familias. Por eso las familias con `"primero": true` van arriba, en el
     orden en que están escritas, y las demás no tienen orden fijo entre ellas: en cada búsqueda
     va antes la familia que trae la lección con más puntaje (no se inventa un orden que no
     existe). Dentro de una familia, los cursos van en el orden de su lista; los módulos de un
     curso, en el orden en que aparecen en el catálogo. Un curso sin familia va al final, por
     orden alfabético, y `buscar` lo avisa cuando la ruta cruza cursos. El validador rechaza un
     curso que no es el de ninguna lección (mal escrito, se iría al final sin que nadie lo note),
     un curso en dos familias, una familia repetida y el campo `"cursos"` de antes (que no se
     ignore en silencio). `catalogo-borrador` copia `familias` al borrador.
   - **Antes de esto:** si la mejor es la lección N y la anterior del mismo curso no salió, una
     línea «Antes de la lección N conviene ver: Lección N-1 · título» (la anterior visible, aunque
     falten números; solo una, sin IA).
   - **`evaluar`:** las cuentas de siempre no cambian. Cada pregunta enseña la ruta que dejaría el
     corte; con `"ruta_esperada": ["id", …]` en `preguntas.json` dice si salió igual, y cuenta los
     controles que no dejan ruta (lo que tiene que pasar con una pregunta sin clase).
   - **Contrato de R4** (§5.2 del handoff original), para que la pantalla de `os/` herede esto:
     además de `cobertura`, `mejor` y `otras`, la respuesta trae

     ```json
     "ruta": [
       {"leccion_id": "mk-contenido-09", "familia": "Marketing",
        "curso": "Marketing y Creación de Contenido con IA", "orden": 9, "titulo": "El mercado de los videos de IA", "url": "https://…",
        "tramos": [{"inicio_s": 275.0, "fin_s": 340.0, "fragmento": "…140 caracteres…"}]}
     ],
     "antes": {"leccion_id": "mk-contenido-08", "orden": 8, "titulo": "…", "url": "https://…"}
     ```

     `ruta` va en el orden del Aula y la mejor es la de `mejor.leccion_id`; `familia` es `null`
     si el curso no está en ninguna (la pantalla puede agrupar por familia y curso, como `buscar`). `tramos` va en orden
     de tiempo y puede venir vacía si la lección entró solo por su resumen; `inicio_s` y `fin_s`
     en `null` son texto escrito de la lección, sin minuto. `antes` es opcional (`null` si no
     aplica). Con `cobertura: "ninguna"`, `ruta` va vacía. Lo que se ve es lo que se dijo: ni el
     resumen ni la línea de contexto salen como fragmento.

## Verificado

- 3-dic-2026, en la máquina del dueño: `probar-pinecone --confirmar` pasó completo contra el
  proyecto de dev (índice `aula-v1` creado, subir, buscar con rerank y borrar). Una pregunta
  gastó 1 read unit, 13 tokens de embedding y 1 rerank unit; el rerank separó el registro
  correcto (0.982) del ajeno (0.000).
- 4-dic-2026, piloto de 3 videos (Bot WPP 1–3, 0.79 h, preview ≈ $0.20 dólares): `transcribir
  --confirmar` completo (1641, 3201 y 3456 palabras) y `trocear` dio 42 trozos de 505 a 1499
  caracteres (unos 1,250 en promedio, cerca de un minuto de clase cada uno), que cubren cada
  video de punta a punta. El solape de un segmento se ve en la muestra (el trozo 1 arranca con la
  última frase del 0).
  Dos cosas de la transcripción: quedan muletillas («este», «agarrar y») aunque el prompt pide
  quitarlas, sin daño para buscar; y en bot-wpp-03 aparece «otro n8n» en una clase que no es de
  n8n, que puede ser un término clave mal aplicado (falta escucharlo).
- 4-dic-2026, `evaluar` sin resúmenes (la base): primer lugar 4/6, entre los 3 primeros 6/6,
  minuto a ±1 min 5/5. Las dos que fallaron eran de bot-wpp-03 y ganó bot-wpp-02 (las dos son de
  Builder Bot). Controles en 0.000 y 0.005 contra 0.707 del acierto más bajo: el rerank separa
  muy bien lo que no está en las clases.
- 4-dic-2026, primer `resumir --confirmar`: costo real menos de $0.01 dólares por las 3 lecciones.
  bot-wpp-02 se cayó porque el modelo escribió los temas como oraciones largas; ahora el prompt
  pide palabras clave cortas y un tema largo se quita con aviso en vez de tirar la lección.
  Los resúmenes repiten lo que la transcripción reconoció mal («LitSale», que puede ser
  Leadsales; «USDT»; «la herramienta de Thomas»): hay que revisarlos antes de subir.
- 4-dic-2026, `evaluar` con resúmenes y contexto: primer lugar 6/6 (antes 4/6), acierto más
  bajo 0.898 (antes 0.707), controles igual de bajos (0.000 y 0.005). Las dos preguntas de la
  lección sobre una clase entera entraron por el resumen. Minuto a ±1 min: 4/5; el que falló
  («¿Qué es Builder Bot Cloud?») salió en 2:06, donde la clase retoma la herramienta después de
  la pregunta del número; el 0:15 esperado era una aproximación. Ojo: son 6 preguntas escritas
  conociendo las clases; la prueba que cuenta es con preguntas reales y más lecciones (R7).

- 7-dic-2026, subida a Loom a mano con Claude Code y OAuth (recorte de 20 s de bot-wpp-01):
  receta → un `PUT` de 11.9 MB a S3 en 2.9 s (~32 Mbit/s) → publicado → visibilidad a OWNER
  (`changed: true`: no nacía privado). Loom AI le cambió el título solo («Sesión de teoría y temas
  futuros»). `subir-loom` replica ese flujo; su firma da lo mismo que botocore.
- 8-dic-2026, primera corrida de `subir-loom` con token de API: el servidor aceptó el token (pasó
  `initialize`), pero `createLoomObjectUpload` contestó `isError` con `statusCode` 401 «missing the
  scope claim». La página de herramientas soportadas dice que Loom sí funciona con token de API, con
  `read:loom:agent-interface` y `write:loom:agent-interface`: el token tiene que ser uno *con
  scopes*. Desde entonces un error de permisos detiene toda la corrida (antes seguía con el
  siguiente video, y con OneDrive «a petición» lo habría descargado para fallar igual).
- 8-dic-2026, con un token con scopes: `subir-loom --solo bot-wpp-01 --confirmar` subió los 412 MB en
  481 s (7 Mbit/s desde la máquina del dueño; la estimación del ensayo usa esa velocidad), creó la
  carpeta «Bot de WhatsApp», publicó dentro de ella y dejó el video en OWNER con su título: quedan
  confirmados los nombres de entrada de `updateLoomObjectVisibility` y el id de
  `createLoomObjectFolder`. No gastó créditos de Rovo (el medidor en admin.atlassian.com/meters no
  se movió; la página de herramientas soportadas solo cobra las marcadas «Enriched», y las de Loom
  no lo están).

- 8-dic-2026, con el corpus ya en Pinecone, 3 preguntas escritas sin las palabras del título:
  «¿Cómo hago que la IA me conteste como si fuera un experto…?» → Prompting 4 (Role prompting) en
  primer lugar [0.818]; «¿Qué gano si me paso de Premium a VIP?» → Onboarding 1 en primer lugar
  [0.852]; «¿Puedo hacer que una IA hable con mi propia voz?» → Clonación de voz (Marketing 19) en
  tercer lugar [0.542], detrás de la 9 [0.932, avatares «gemelo digital»] y la 18 [0.566,
  avatares]. Las tres buscaron entre todos los cursos y no se mezclaron temas ajenos arriba. Con
  el corte de 0.3, «Más ventajas de VIP y Premium» (Onboarding 6, 0.297) quedaría fuera de la
  ruta: otra señal de que el corte se fija con preguntas reales (R7).

## Pendiente

- Precio de Pinecone en `tools/pricing.json`: el dueño dio las dimensiones de base de datos; faltan
  los nombres de los planes y la sección de inferencia (embedding y rerank).
- Piloto con 3 videos: falta `subir` y `evaluar` sin resumen, luego `resumir`, volver a subir y
  `evaluar` otra vez para comparar; en `catalogo.json`
  faltan las ligas reales y confirmar el curso («Bot de WhatsApp») y el título de la lección 3.
- Si los términos clave meten palabras que no se dijeron (ver «otro n8n»), pasar de una lista
  global a una por curso.
- Loom: la subida completa (~60 GB; a 7 Mbit/s son unas 19 h, se puede cortar y retomar). Antes,
  el catálogo con cursos y títulos buenos (de ahí salen el título y la carpeta en Loom). Decidir la
  visibilidad final (para verlos desde Skool hace falta `public`), si Loom AI respeta el título que
  se pone y cuándo pasa la liga de Loom al catálogo. Puede correr a la par del RAG (otra
  terminal): `transcribir` solo manda el audio (~30 MB por hora de clase).
- Familias (8-dic): falta la tercera sección de la Academia de Fundamentos (no está subida; el
  dueño la sube a mano y se agrega a su familia) y dónde van Empieza aquí, Onboarding y
  Onboarding Pro NEO (el dueño lo dice). Mientras, esos tres van al final con aviso. El curso
  «Bot de WhatsApp» se llama «Vende 24/7 en WhatsApp»: ya cambió en el catálogo; lo subido a
  Pinecone trae el nombre viejo en el encabezado hasta volver a correr `subir` de esas lecciones
  (no se vuelve a transcribir ni a resumir: la huella es de lo dicho).
- Grabaciones en el panel del admin (subir, sustituir, eliminar): diseño en
  `docs/AULA-GRABACIONES.md`. Falta construir la lógica de este lado.
- **«Pregúntale a la clase» en la API (OS·43.2, 9-dic):** `POST /api/os/pregunta` y
  `GET /api/os/pregunta/estado` en `server/os_pregunta_api.py`; la respuesta la arma
  `pipeline/aula_pregunta.py` y el tope diario (20 por persona, día de México) vive en
  `pipeline/dynamo/pregunta.py`. Orden: validar → tope → moderar sin trazas → buscar (k 20, rerank
  8) → armar → sumar solo si `cobertura` no es `ninguna`. Cada búsqueda va al contador de costos
  como «pregunta» con `usd=None`. Apagada (503 `no_disponible`) sin `PINECONE_API_KEY` o sin
  `AULA_UMBRALES` («parcial,alta»; el de `parcial` es también el corte de la ruta); las dos viajan
  a SSM con `tools/ssm_env.py`. Sin IA en v1. Falta la pantalla de `os/` y calibrar los umbrales
  (R7).
- Lo demás del handoff sigue igual: armar la temporada (R6), eval y umbrales (R7), producción (R8).
