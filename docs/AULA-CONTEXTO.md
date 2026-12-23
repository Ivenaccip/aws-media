# RAG del Aula y subida a Loom — contexto para otra sesión

Al 8-dic-2026. Es para una sesión que necesita entender cómo funciona el RAG de las clases y la
subida a Loom sin haberlos construido (por ejemplo, la del panel del admin). Lo complementa
`docs/AULA-GRABACIONES.md` (subir, sustituir y eliminar desde el panel).

- **Repo:** `ivenaccip/aws-media`.
- **Rama:** todo vive en `claude/cool-feynman-zugc41`.
- **Leer un archivo sin cambiar de rama:**
  `git show origin/claude/cool-feynman-zugc41:<ruta>`.

## 1. Qué es

**Un buscador sobre las clases del Aula** (la comunidad en Skool).
- Son 109 lecciones en 12 cursos, unas 30 horas de video más el texto de algunas lecciones.
- Una pregunta devuelve «Clase X, desde el minuto 12:40» con su liga.
- Debajo trae la **ruta en el curso**: las demás clases que contestan, en el orden en que se
  recorre el Aula.

**La pantalla del OS para esto es «Pregúntale a la clase» (R4) y todavía no está construida.** El
diseño original es `docs/os-v4/HANDOFF-RAG.md`, en la rama `claude/zen-hamilton-2o4fus`, la de
`os/`. Las dos ramas no se han juntado.

**Aparte, las mismas clases se suben a Loom.** Así las ligas son propias y no dependen de Skool.

## 2. Dónde corre y cómo va

**Todo lo real corre en la máquina Windows del dueño:**
- cmder, el repo en `D:\aws-project` y un venv de Python 3.10;
- los videos están en su OneDrive y las claves en el `.env` de la raíz.

**Desde una sesión en la nube no hay salida a Pinecone ni a OneDrive.** La sesión escribe y prueba
el código con dobles (pruebas sin red); el dueño corre los comandos y pega la salida.

**Estado:**
- **Pinecone:** el corpus ya está en el proyecto de dev.
  - En el piloto de 3 videos, con preguntas de prueba, la lección correcta salió primero en 6 de 6.
  - En 3 preguntas escritas sin las palabras del título: 2 en primer lugar y la tercera en tercer
    lugar.
- **La búsqueda** ya muestra la respuesta directa y la ruta por familias de cursos.
- **Loom:**
  - La primera subida real funcionó: una clase de 412 MB.
  - La subida completa (unos 60 GB, ~19 h) la corre el dueño por tandas; pregúntale cuánto lleva.
  - Las ligas del catálogo todavía son `https://www.skool.com/POR-LLENAR-…`. Pasar ahí las ligas
    de Loom está pendiente.
- **Falta:**
  - R4, la pantalla;
  - R7, los umbrales con preguntas reales de alumnos;
  - R6 y R8, la temporada y producción con su propio proyecto de Pinecone;
  - Grabaciones.

## 3. El flujo

```
catálogo → transcribir (AssemblyAI) → trocear → resumir (OpenAI) → subir (Pinecone) → buscar / evaluar
                                                         subir-loom (Loom), aparte
```

Todo se corre con `python tools/ingesta_aula.py <paso>`, desde la raíz del repo; el docstring de
esa herramienta trae todos los comandos.

- `--solo id1,id2` limita cualquier paso a esas lecciones.
- **Lo que cuesta** (`transcribir`, `resumir`, `subir`, `subir-loom`, `crear-indice`) es un
  ensayo que enseña el costo si no lleva `--confirmar`.
- Cada corrida con `--confirmar` deja un registro en `work/aula/registros/<acción>-<fecha>.log`.

## 4. El catálogo: el contrato de cada lección

Archivo: `media/library/aula/catalogo.json`, validado por `pipeline/aula_catalogo.py`.

- **Por lección:**
  - obligatorios: `id`, `curso`, `orden`, `titulo` y `url`;
  - opcionales: `modulo`, `archivo` (la ruta del video dentro de la carpeta de OneDrive), `texto`,
    `duracion_min`, `nivel`, `herramienta` y `visible`.
- **El `id`** (por ejemplo `bot-wpp-03`) es el prefijo de los registros en Pinecone: es ASCII y
  estable. Cambiarlo deja huérfanos sus trozos y **no se vuelve a usar**.
- **`visible: false`** saca la lección de la búsqueda al instante, porque la búsqueda filtra por la
  lista de ids visibles del catálogo.
- **`familias`** (arriba, junto a `lecciones`) es el orden del Aula; lo decidió el dueño:

  | Familia | Cursos, en orden | Lugar |
  |---|---|---|
  | Academia de Fundamentos | Prompting → Flash Básico (la tercera sección no está subida) | Siempre primero |
  | Claude | Claude 101 → Claude Chrome → Claude Cowork | Sin orden fijo |
  | Marketing | Marketing y Creación de Contenido con IA → Blotato («Marketing v2.0» fue una corrección que no se hizo: fuera del catálogo desde el 9 dic) | Sin orden fijo |
  | Automatizaciones | Vende 24/7 en WhatsApp | Sin orden fijo |

  - En cada búsqueda, entre las familias sin orden fijo va antes la que trae la lección con más
    puntaje.
  - Empieza aquí, Onboarding y Onboarding Pro NEO aún no tienen familia: van al final, con aviso.
- **La liga, el título y el curso NO entran a Pinecone;** salen del catálogo al responder. Cambiar
  de Skool a Loom, renombrar u ocultar es editar el catálogo, sin volver a subir.

## 5. Transcribir, trocear y resumir

**Transcribir** (`pipeline/transcripcion.py`):
- AssemblyAI con `universal-3-5-pro`, en español fijo.
- Es transcripción para buscar, no para editar: sin muletillas, con la jerga en inglés tal cual.
- Términos clave opcionales en `media/library/aula/terminos.txt`.
- Solo se manda el audio (~30 MB por hora de clase).
- Tarifa en `tools/pricing.json`: $0.21 dólares por hora, $0.26 con términos clave.
- **Se transcribe UNA vez por lección:** el canónico se guarda en
  `media/library/aula/transcripts/` (fuera de git) y no se vuelve a pagar.
- El id de la transcripción se anota en `_pendientes.json` antes de esperar: si se corta, retoma
  sin pagar dos veces.

**Trocear** (`pipeline/aula_trozos.py`, gratis):
- Une segmentos hasta 1200–2000 caracteres (~1 minuto de clase), con un segmento de solape.
- El texto que se embebe es:
  1. el encabezado `Curso: … · Lección N: título`;
  2. una línea `Contexto: …`, si hay resumen;
  3. lo que se dijo.

**Resumir** (`pipeline/aula_resumen.py`, opcional pero recomendado):
- Usa gpt-6-luna (antes gpt-5-mini, que OpenAI retiró el 2026-12-22), una llamada por lección.
- Devuelve el resumen, los temas y una línea de contexto por trozo.
- El resumen sube como un registro más.
- Cada contexto va amarrado a la huella de su trozo: si el troceo cambia, el resumen se ignora
  hasta volver a resumir.
- Los resúmenes se guardan en `media/library/aula/resumenes/` (fuera de git) y el dueño los puede
  corregir a mano.
- Cuesta menos de $1 dólar para las 30 h.
- En el piloto subió los aciertos en primer lugar de 4/6 a 6/6.

## 6. Pinecone

**El índice:**
- Proyecto de dev, índice `aula-v1`, namespace `clases`, AWS us-east-1, SDK `pinecone==10.3.0`.
- Embedding integrado `llama-text-embed-v2`, que no se cambia en un índice que ya existe.
- Rerank en una segunda llamada con `bge-reranker-v2-m3`; los puntajes van de 0 a 1.

**El registro y sus claves:**
- Campos: `_id`, `texto`, `leccion_id`, `tipo`, `inicio_s`, `fin_s` y `version_corpus`. Nada de la
  persona ni la liga.
- Claves:
  - `<id>#v#<n>` es lo dicho;
  - `<id>#t#<n>` es el texto escrito;
  - `<id>#r#0` es el resumen.

**Cómo se escribe:**
- **`subir` reemplaza:** primero suben los trozos nuevos y después se borran los sobrantes de esa
  lección (por el prefijo `<id>#`).
- Lo recién subido tarda unos segundos en salir en la búsqueda.

**Precio:** todavía no está en `pricing.json`, así que todo dice «sin precio confirmado».

**Código:** `pipeline/buscador_pinecone.py` es el único archivo que importa `pinecone`.
`pipeline/buscador.py` es la interfaz y trae un motor falso en memoria para las pruebas.

## 7. La búsqueda

1. **Busca solo entre las lecciones visibles** del catálogo. Pinecone trae 20 y el rerank deja 8.
2. **El corte decide qué sale.**
   - `buscador.CORTE` es 0.3, provisional hasta R7.
   - Va ANTES de ordenar: si no, ordenar por curso subiría basura a la cabeza.
   - En las pruebas, los aciertos sacaron 0.8–0.9 y las preguntas sin clase, menos de 0.01.
3. **Respuesta directa:** la lección de más puntaje, con su minuto y un fragmento de lo que se
   dijo.
   - Si entró por su resumen, el minuto sale de su mejor trozo: el resumen nunca se muestra como
     prueba.
   - Si ni esa pasa el corte: «ninguna clase contesta esto con seguridad».
4. **Ruta en el curso** (`buscador.ruta_por_curso`): las lecciones que pasaron el corte.
   - Van en el orden familia → curso → módulo → número de lección.
   - Dentro de cada lección, sus momentos van en orden de tiempo; los que están a menos de 30 s se
     juntan en un tramo «12:40–18:10». Son a lo más 3 por lección.
5. **«Antes de esto conviene ver»:** la lección anterior del mismo curso, si no salió en la ruta.
6. **No hay IA generativa en la v1:** es solo búsqueda.

**Contrato de R4** (`POST /api/os/pregunta`, detalle en la decisión 8 de `docs/AULA-RAG.md`):
- La pregunta lleva de 10 a 500 caracteres. El tope es de 20 por persona al día (día de México) y
  se modera antes de buscar.
- La respuesta trae `cobertura`, `mejor`, `otras`, `ruta` y `antes`:

```json
{"cobertura": "alta | parcial | ninguna",
 "mejor": {"leccion_id": "…", "titulo": "…", "url": "…", "inicio_s": 760.0, "fragmento": "…140…"},
 "ruta": [{"leccion_id": "…", "familia": "Marketing", "curso": "…", "orden": 9, "titulo": "…",
           "url": "…", "tramos": [{"inicio_s": 275.0, "fin_s": 340.0, "fragmento": "…"}]}],
 "antes": {"leccion_id": "…", "orden": 8, "titulo": "…", "url": "…"}}
```

## 8. La subida a Loom

**Por qué así:**
- Loom no tiene API REST abierta y sus SDK no suben archivos que ya existen.
- Lo único documentado es el **servidor MCP de Atlassian**: `https://mcp.atlassian.com/v2/mcp`.
- `pipeline/aula_loom.py` le habla directo, sin Claude de por medio, por JSON-RPC sobre HTTP.

**Acceso:**
- Va con un token de API de Atlassian (Basic email:token).
- El token tiene que ser **«with scopes»**, con `read:loom:agent-interface` y
  `write:loom:agent-interface`. Uno normal entra, pero Loom contesta 401 «missing the scope claim».
- El admin de la organización tiene que activar el acceso por token.
- El workspace de Loom tiene que estar ligado a un sitio de Atlassian Cloud.
- Subir videos solo se puede en los planes Business, Business + AI o Enterprise.
- En el `.env` van `ATLASSIAN_EMAIL`, `ATLASSIAN_API_TOKEN` y `LOOM_SITIO`.

**Pasos por video** (`subir-loom`):
1. `ffprobe` lee el video. Los límites de Loom son 4 GB, 12 h y 60 fps. Los videos son QuickTime
   con extensión `.mp4` y se declaran como `video/quicktime`.
2. `createLoomObjectUpload` da una «receta»: una `putUrl` de S3 con credenciales temporales.
3. Un `PUT` firmado con SigV4. Detalle que costó: los dos puntos de la hora en el `keyPath` se
   firman como `%3A`.
4. `publishLoomObject` lo publica dentro de la carpeta del curso. La carpeta se crea con
   `createLoomObjectFolder` la primera vez. Devuelve `ari` y `url`.
5. `updateLoomObjectVisibility`:
   - la visibilidad con la que nace un video no se puede leer, así que se fija justo después;
   - por omisión es privado (`OWNER`); con `--visibilidad` puede ser `workspace` o `public`;
   - para verlo desde Skool hace falta `public` (decisión pendiente del dueño).
6. Título `Curso · N. Título`. Loom AI a veces cambia el título solo, así que hay que revisarlo.

**Estado y lista:**
- **Estado:** `media/library/aula/loom.json` (fuera de git).
  - Por video (la llave es su ruta): `ari`, `url`, `carpeta`, `visibilidad`, `titulo`.
  - Por curso: el id de su carpeta.
  - Se guarda tras cada paso: volver a correr sigue donde se quedó y no vuelve a subir lo que ya
    está.
- **Qué se sube** lo decide el dueño en `media/library/aula/loom-lista.txt`: 111 de 118 videos.
  Esa misma lista arma el catálogo del RAG (`catalogo-borrador --lista`).

**Velocidad y costo:**
- Desde la máquina del dueño, ~7 Mbit/s: 412 MB tardaron 481 s.
- Subir no se cobra aparte: va en el plan de Loom.
- La primera subida no gastó créditos de Rovo; se verifica en `admin.atlassian.com/meters`.

**Errores:**
- Un error de permisos detiene toda la corrida.
- Un error de un solo video lo salta y lo deja «sin terminar».
- **No conocemos una herramienta del MCP para borrar videos** (importa para Grabaciones).

## 9. Reglas que aplican (CLAUDE.md y el dueño)

- **Precios solo de `tools/pricing.json`**, escritos «$0.26 dólares por hora», jamás «centavos».
  Sin precio, no corre.
- **Todo lo que cuesta** enseña el costo antes y corre solo con `--confirmar`.
- **Las claves** van solo en el `.env` o `.env.local` del dueño (o en SSM en el servidor). Nunca en
  git ni en el chat; nunca se imprimen tokens ni ligas firmadas.
- **El dueño decide el orden de los cursos, los títulos y la visibilidad.** No se inventan.
- **Con el dueño:**
  - español de Latinoamérica;
  - cada comando en su propio bloque para copiar;
  - las variables van como líneas del `.env` (en cmd no hay `export`);
  - cuando pida ideas, 90 % de temas que no conoce.

## 10. Dónde leer más

| Archivo | Qué trae |
|---|---|
| `docs/AULA-RAG.md` | Las decisiones (1 a 8), lo verificado y lo pendiente |
| `docs/AULA-RAG-HANDOFF.md` | Para seguir construyendo el RAG: lo que sigue y las trampas |
| `docs/AULA-GRABACIONES.md` | Subir, sustituir y eliminar desde el panel |
| `tools/ingesta_aula.py` | Su docstring: todos los comandos y qué se guarda dónde |
| `docs/SCHEMA.md` | El transcript canónico |
