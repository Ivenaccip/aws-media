# HANDOFF — RAG de las clases del Aula (Irremplazables OS v4)

**Fecha:** 2026-12-03 · **Estado:** diseño; no hay código del RAG del OS. · **Para:** el dueño (secciones 0 a 2)
y la sesión que lo construya (todo). · **Origen:** la fila «Armar la temporada con RAG (Pinecone)» de
`docs/os-v4/FASES.md` (Fase 1 · Lógica / back) y la propuesta del dueño de usar **Pinecone**.

Marcas: **[V]** = lo verifiqué en el repo. **[POR VERIFICAR]** = dato de Pinecone que no pude abrir en su
documentación (desde esta sesión `docs.pinecone.io` no responde; lo que digo de Pinecone sale de su
buscador de documentación y se confirma antes de construir). **Sin precio confirmado** = no está en
`tools/pricing.json` (la única fuente de precios del repo; no se inventa ninguno).

---

## 0. Resumen en una pantalla (para el dueño)

**Qué hace.** Un solo índice con las clases del Aula de Skool (el texto de cada lección y la transcripción
de sus videos) sirve a tres lugares del OS:

1. **Armar la temporada** (el rompecabezas). Junta la ficha de la persona y su camino con las clases, y
   devuelve los 16 pasos: 4 semanas × (3 pasos + 1 entrega). Cada paso lleva su clase, su liga, el minuto
   y la herramienta del OS que ayuda.
2. **«Pregúntale a la clase»** (Herramientas › Central). La persona pregunta y le responde «Clase X, desde
   el minuto 12:40».
3. **«Ver clase» en cada paso de Mi roadmap.** Hoy muestra el aviso «El enlace a la clase llega con el
   RAG» (`os/src/screens/Roadmap.tsx:40`).

**¿Pinecone?** Sí sirve, con tres condiciones:

1. Va detrás de una interfaz `buscar()` de un archivo, para poder cambiarlo sin tocar lo demás.
2. Un proyecto de Pinecone por entorno (dev y prod), con claves separadas.
3. Su precio entra a `tools/pricing.json` antes de encenderlo.

El repo ya tomó dos decisiones de almacén vectorial distintas, y conviene saberlo antes de sumar una
tercera (sección 2, D1):

- `/automatiza` usa **S3 Vectors** de AWS (`pipeline/vectores.py`, 28-sep).
- La «Guía de clases» de `web/` planeó guardar **el índice como archivos en S3** (`docs/DISENO-GUIA.md`
  §4.3, 19-oct).

**Lo que ya existe y se recicla** [V]:

- **Subir los videos de las clases.** El admin «4 · Clases» ya está construido (`server/clases_admin_api.py`).
- **Transcripción con AssemblyAI** a $0.21 dólares por hora (`tools/pricing.json`).
- **Troceo por tiempo** ya diseñado (`docs/DISENO-GUIA.md` §4.7).
- **Claude como modelo que razona** (`pipeline/claude_rag.py`), con su eval y sus trazas enmascaradas.

**Cuánto cuesta (lo que tiene precio).**

- **Preparar el corpus:** horas de video × $0.21 dólares. Por ejemplo, 30 horas = **$6.30 dólares**
  (las 30 horas son un supuesto).
- **Armar una temporada con Claude Sonnet 5.5:** del orden de **$0.04 dólares** (tokens supuestos,
  sección 7).
- **Pinecone** (almacenamiento, lecturas, embeddings, rerank): **sin precio confirmado**. Verifica tu
  crédito y los límites del plan en el dashboard de Pinecone.

**Qué necesito de ti para arrancar** (las 8 decisiones de la sección 2). Las tres que bloquean:

- **D1:** ¿Pinecone sí?
- **D3:** ¿cómo sale el contenido del Aula de Skool?
- **D4:** ¿cuántas horas de video hay y dónde están los archivos originales?

---

## 1. Lo que YA existe (no reconstruir)

| Pieza | Dónde | Qué se toma |
|---|---|---|
| Admin «4 · Clases» (S1 de la Guía) | `server/clases_admin_api.py`, `pipeline/clases.py`, tablas `clases` y `clases_config` | Crear clase, subir el video a `clases/<id>/video.<ext>` (nunca por CDN), medir duración. **Construido** [V] |
| Plan de transcripción en la nube | `docs/DISENO-GUIA.md` §3.1, §3.4 y S4 | Cola + worker que llama a AssemblyAI, guarda el id antes de esperar y no paga dos veces. **Diseñado, no construido** |
| Canónico de transcript | `docs/SCHEMA.md` | Palabras con `start`/`end` y `segments[]`: la unidad de troceo |
| Troceo por tiempo | `docs/DISENO-GUIA.md` §4.7 | Segmentos acumulados en trozos de ~1 200 a 2 000 caracteres, con 1 segmento de solape, `inicio_s`/`fin_s` reales y el título dentro del texto embebido |
| Ingesta con «sí» | `tools/ingesta.py` | Patrón `ensayo` / `subir --confirmar`, claves deterministas que reemplazan en vez de duplicar |
| Modelo que razona | `pipeline/claude_rag.py` | Cliente de Claude con `effort` explícito, `fallbacks`, sin prefill ni `tool_choice` forzado, tokens guardados para el costo |
| Eval | `tools/eval_rag.py` | Patrón `ensayo` / `correr --confirmar` y reporte en `work/eval/` |
| Trazas | `pipeline/trazas_rag.py` | Langfuse con `enmascarar()` (correos y teléfonos) |
| Moderación | `pipeline/moderacion.py` `revisar(..., sin_trazas=True)` | Antes de cualquier búsqueda con texto de la persona |
| Sondeo del front | `web/src/nucleo/sondeo.ts` (`ESCALERA` 5 s, 5 s, 5 s, 10 s…) | Mismo ritmo para esperar la temporada |
| Front del OS | `os/src/data/contenido.ts` (`Camino`, `Paso`, `HERR`), `os/src/lib/ficha.ts` (`Lectura`, `Deduccion`) | El contrato de salida (sección 5) |

La Lambda del API **no** está en una VPC [V] (`infra/stacks/api.py`): ya sale a internet (llama a OpenAI
y Anthropic), así que puede llamar a Pinecone sin infraestructura nueva.

---

## 2. Decisiones del dueño (8)

### D1. ¿Pinecone, archivos en S3 o S3 Vectors?

| | **Pinecone** (tu propuesta) | Archivos en S3 (`DISENO-GUIA` §4.3) | S3 Vectors (lo de `/automatiza`) |
|---|---|---|---|
| Embeddings | Los **hospeda Pinecone** (modelos multilingües, sección 4). Una cosa menos que integrar | Los calcula nuestro código (OpenAI o Gemini) | Igual que archivos |
| Reranker | **Hospedado** (`bge-reranker-v2-m3`, multilingüe) en la misma búsqueda | No hay; habría que agregarlo | No hay |
| Filtros por curso, camino o nivel | Sí, por metadatos | A mano, en Python | Sí, con metadatos filtrables fijados al crear |
| Infra AWS nueva | Ninguna (la Lambda ya sale a internet) | Ninguna | Índice nuevo y tocar dos guardianes de `tests/test_entornos.py` |
| Datos fuera de AWS | **Sí**: el corpus y el texto de cada pregunta pasan por Pinecone. Va en el aviso de privacidad | No | No |
| Precio | **Sin precio confirmado** | S3: sin precio confirmado | Consultas: sin precio confirmado |
| Escala | Sobrada | Cómodo hasta ~10 000 trozos | Sobrada |

**Recomendación: Pinecone, con las tres condiciones del resumen.** La razón de peso es la calidad del
armado de la temporada: elegir la clase correcta para cada paso, entre varios cursos, en español y con
jerga en inglés, mejora con un reranker. Pinecone lo da hospedado, junto con los embeddings, y así la otra
sesión escribe menos código.

El corpus es chico (unos miles de trozos), así que Pinecone no es *necesario*; es lo más cómodo. Si
dices que no, este documento sirve igual con los archivos en S3: solo cambia el adaptador de la
sección 4.

Si dices que sí, la §4.3 de `DISENO-GUIA.md` (el índice como archivos) queda reemplazada y hay que
anotarlo ahí.

### D2. ¿Embeddings de Pinecone o de OpenAI?

- **Hospedados en Pinecone (recomendado):** `llama-text-embed-v2` o `multilingual-e5-large` (sección 4).
  Su precio no está en `pricing.json`.
- **OpenAI `text-embedding-3-small`:** tiene precio confirmado (0.02 dólares por millón de tokens,
  `tools/pricing.json` §`rag.modelos`) y ya se usa en dev. Con este camino, Pinecone guarda los vectores
  pero no los calcula, y se pierde la búsqueda por texto integrada.
- **Ojo:** el modelo **no se puede cambiar después de crear el índice** (referencia 2026-07 de Pinecone)
  [POR VERIFICAR]. Cambiarlo es crear otro índice y volver a subir todo. Barato, porque los transcripts
  quedan guardados en S3.

### D3. ¿Cómo sale el contenido del Aula de Skool?

No conozco una API pública de Skool para el Aula [POR VERIFICAR]. En `FASES.md` ya está pendiente «la
herramienta que entrega el dueño» para los perfiles.

**Recomendación:** que el contrato sea un **catálogo** en `media/library/aula/catalogo.json`, una fila
por lección (sección 3.1). Se llena como se pueda: a mano, con una exportación o con tu herramienta. El
RAG solo lee el catálogo.

**Necesito de ti:** los cursos del Aula que entran (hoy los caminos apuntan a «Sácale el Jugo a Claude»,
«Industrial y Autónoma», «Distrito Comercial» y «Distrito Creativo» [V], `os/src/data/contenido.ts`) y
cuántas lecciones tiene cada uno.

### D4. ¿Dónde están los videos y cuántas horas son?

- **Recomendación** (la misma de `DISENO-GUIA` D5): **subir los archivos originales** por el admin
  «4 · Clases».
- **No** se descargan de Skool, YouTube ni Loom: va contra sus términos, y en YouTube además cuesta la
  descarga.
- **Necesito de ti:** horas totales y el peso del archivo más grande (el tope por archivo hoy es 5 GiB
  y 2 horas, `pipeline/clases.py`).

### D5. «Ver clase»: ¿liga a Skool o reproductor propio?

- **Liga a la lección de Skool:** no sé si Skool acepta abrir un video en un minuto [POR VERIFICAR]. Si
  no, la pantalla dice «Míralo desde el 12:40» y abre la lección.
- **Reproductor propio:** con el video de `clases/` y una URL firmada, ya diseñado en
  `DISENO-GUIA.md` §6.1. Arranca en el minuto exacto.
- **Recomendación:** liga a Skool en v1 (la persona sigue dentro de la comunidad, donde están los
  comentarios), con el minuto escrito. El reproductor propio, si el minuto resulta importante.

### D6. ¿Qué modelo arma la temporada?

**Claude Sonnet 5.5** como punto de partida (la mitad del precio de Opus 5.5 por token, según
`pricing.json`). Opus 5.5 entra al eval como candidato, el mismo esquema que `/automatiza`
(`RAG_MODELO`).

### D7. ¿Un corpus para el OS y para la Guía de `web/`, o solo el OS?

**Recomendación:** un solo corpus y un solo índice. La Guía de `web/` y el OS consultan lo mismo; las
clases se suben y se transcriben una vez.

### D8. Topes de uso (el OS v4 no tiene créditos)

**Propuesta provisional,** a recalibrar con el uso:

- **Temporada:** 1 armado en curso a la vez y 3 armados por semana por persona.
- **«Pregúntale a la clase»:** 20 preguntas al día por persona (día de México).

En los dos casos, lo que la moderación rechaza no cuenta.

---

## 3. El corpus

### 3.1 Catálogo de lecciones (`media/library/aula/catalogo.json`)

```json
{
  "version": 1,
  "lecciones": [
    {
      "id": "sjc-03",
      "curso": "Sácale el Jugo a Claude",
      "modulo": "Bases",
      "orden": 3,
      "titulo": "Claude 101: Instrucciones, Projects y Skills",
      "url": "https://www.skool.com/irremplazables/classroom/…",
      "texto": "Lo que dice la lección escrita en Skool (puede estar vacío)",
      "clase_id": "<id de la tabla clases, si tiene video subido>",
      "duracion_min": 18,
      "nivel": "cero",
      "herramienta": "COI",
      "visible": true
    }
  ]
}
```

- `id`: estable y corto. Es el prefijo de las claves en Pinecone; cambiarlo duplica.
- `nivel`: `cero`, `a_veces`, `diario` o `construye`. Las cuatro respuestas de `OPC_NIVEL` en
  `os/src/lib/ficha.ts`. Opcional.
- `herramienta`: un nombre de `HERR` (`os/src/data/contenido.ts`). Opcional.
- `visible: false`: la lección no sale en ninguna búsqueda. Es el equivalente de «Lista no es visible» de
  la Guía.
- Un validador (`pipeline/aula_catalogo.py`) rechaza:
  - ids repetidos;
  - `url` fuera de `https://www.skool.com/`;
  - `herramienta` que no exista;
  - `clase_id` que no exista en `clases`.

### 3.2 Qué se indexa

| Tipo | Origen | Troceo | Clave en Pinecone |
|---|---|---|---|
| `texto` | `lecciones[].texto` | Por párrafos, mismo tope de caracteres | `<id>#t#<n>` |
| `video` | Canónico de `clases/<clase_id>/transcript.canonical.json` | Por tiempo (`DISENO-GUIA` §4.7) | `<id>#v#<n>` |

- **Texto que se embebe:** `Curso: {curso} · Lección {orden}: {titulo}\n{texto}`. El minuto no va en el
  texto, va en los metadatos.
- **Tope por trozo:** depende del modelo de D2. `multilingual-e5-large` acepta del orden de 512 tokens
  [POR VERIFICAR]: con él, trozos de **1 600 caracteres o menos**. `llama-text-embed-v2` acepta más
  [POR VERIFICAR]. Un trozo que se pase debe tronar en la ingesta, no cortarse en silencio (la regla de
  `tools/ingesta.py`).
- **Tamaño esperado:** 30 a 55 trozos por hora de video (`DISENO-GUIA` §4.3). 30 horas ≈ 900 a 1 650
  trozos, más los textos.

### 3.3 Registro (lo que guarda Pinecone)

```json
{
  "_id": "sjc-03#v#7",
  "texto": "Curso: Sácale el Jugo a Claude · Lección 3: Claude 101…\nY aquí es donde…",
  "leccion_id": "sjc-03",
  "curso": "Sácale el Jugo a Claude",
  "orden": 3,
  "tipo": "video",
  "inicio_s": 760.4,
  "fin_s": 868.1,
  "titulo": "Claude 101: Instrucciones, Projects y Skills",
  "url": "https://www.skool.com/irremplazables/classroom/…",
  "nivel": "cero",
  "herramienta": "COI",
  "version_corpus": 1
}
```

- **Nunca entra a Pinecone nada de la persona:** ni su ficha ni sus preguntas, ni ningún dato de miembros.
  Solo el corpus de clases. Lo fija una prueba (sección 8).
- **`visible` no va en Pinecone:** se filtra con el catálogo, en nuestro código. Ocultar una lección es
  inmediato y no obliga a volver a subir.
- **Borrar:** al re-trocear una lección, primero se borran sus registros por prefijo de id (`<id>#`) y
  luego se suben los nuevos. Así no quedan trozos fantasma (el problema que `tools/ingesta.py` no
  resuelve). Pinecone permite listar por prefijo de id [POR VERIFICAR].

---

## 4. Pinecone: cómo se monta

| Qué | Valor | Nota |
|---|---|---|
| Proyectos | **Uno por entorno**: `irremplazables-dev` y `irremplazables-prod` | Una clave de dev no puede tocar prod: el mismo principio que `docs/RAG_TESTERS.md` |
| Claves | `PINECONE_API_KEY` en el `/env` de SSM de cada entorno; agregarla a `CLAVES` de `tools/ssm_env.py` [V] | Nunca en el chat ni en un commit. Si Pinecone permite claves de **solo lectura**, la Lambda del API usa esa y la de escritura vive solo en la máquina del dueño (`tools/ingesta_aula.py`) [POR VERIFICAR] |
| Índice | `aula-v1`, serverless, **AWS us-east-1** (la misma región de la infra) | Con **embedding integrado** (D2). La versión va en el nombre: un modelo nuevo = `aula-v2` |
| Namespace | `clases` | Uno solo; no hay datos por persona que separar |
| Modelo de embedding | `llama-text-embed-v2` (el que Pinecone recomienda por defecto; 26 idiomas) **o** `multilingual-e5-large` (1024 dimensiones, multilingüe) | Se elige con el eval (R7): se crean los dos índices en dev, se comparan y se borra el perdedor |
| Reranker | `bge-reranker-v2-m3` (multilingüe), en la misma llamada de búsqueda | Pinecone también lista `cohere-rerank-3.5` y `pinecone-rerank-v0` |
| SDK | Paquete `pinecone` de PyPI, **versión fijada** en `requirements.txt` (regla del repo) | Pinecone cambió su API en 2026: la referencia **2026-07** define el índice con un esquema (campo `semantic_text`), y una guía suya llama «legacy Records API» al camino de `create_index_for_model`. **Antes de escribir código:** leer `https://docs.pinecone.io/AGENTS-PYTHON` (su guía para agentes) y la referencia vigente, y escribir el adaptador contra esa versión [POR VERIFICAR] |

**Un solo archivo importa `pinecone`:** `pipeline/buscador_pinecone.py`. Lo demás llama a la interfaz:

```python
# pipeline/buscador.py
@dataclass(frozen=True)
class Hallazgo:
    clave: str          # "sjc-03#v#7"
    leccion_id: str
    puntaje: float      # el del reranker si hubo rerank; si no, el de similitud
    inicio_s: float | None
    fin_s: float | None
    texto: str          # para el fragmento y para el prompt de la temporada

def buscar(consulta: str, *, cursos: list[str] | None = None, k: int = 20,
           rerank: int | None = 8) -> list[Hallazgo]: ...
```

- Adaptadores: `pinecone` y `falso` (vectores de juguete, para todas las pruebas).
- Se elige con la variable `AULA_BUSCADOR`. Si es `pinecone` y falta la clave, responde
  `no_disponible`; **nunca** cae en silencio al falso.

---

## 5. Contrato con el front (`os/`)

### 5.1 Armar la temporada: asíncrona

El rompecabezas ya promete «suele tardar 2 minutos» (`os/src/screens/Rompecabezas.tsx:236`) y la Lambda
del API corta a los 29 s. Va por **cola + worker**, el patrón de `/automatiza` (`server/publico_api.py`
y `worker/publico.py`).

`POST /api/os/temporada`:

```json
{
  "ficha": { "meta": "…", "hoy": "…", "tiempo": "…", "freno": "…",
             "para": ["Para mi negocio"], "nivel": "Empiezo de cero", "busca": "Ahorrar tiempo en mi trabajo" },
  "camino": "Empezar desde cero",
  "horas_semana": 3
}
```

Responde `202 {"id": "…", "estado": "armando"}`.

`GET /api/os/temporada/{id}`:

```json
{
  "estado": "lista",
  "pasos": [
    { "s": 1, "t": "Arma tu primer COI", "m": 20, "h": "COI", "premio": true,
      "clase": { "leccion_id": "sjc-03", "titulo": "Claude 101: Instrucciones, Projects y Skills",
                 "url": "https://www.skool.com/…", "inicio_s": 760, "curso": "Sácale el Jugo a Claude" } },
    { "s": 1, "t": "Tu lista de lo que se repite", "m": 30, "ent": true }
  ],
  "sencilla": false
}
```

- **`estado`:** `armando` mientras trabaja. Al terminar, `lista`, o `no_salio` con `sencilla: true` y
  los pasos de la versión sencilla.
- **Cambio en el front:** `Paso.c` (hoy un string) pasa a `clase?: {leccion_id, titulo, url, inicio_s,
  curso}`. Se tocan `os/src/data/contenido.ts`, `Roadmap.tsx` («Ver clase» abre `url` y muestra el
  minuto) y `Rompecabezas.tsx` (estados reales en vez de la animación de muestra).
- **«Ver la versión sencilla»** ya existe en el front. Son las lecciones del curso del camino en su
  `orden`, sin IA y sin ficha: es lo que sale cuando el armado falla.

### 5.2 «Pregúntale a la clase»: síncrona

`POST /api/os/pregunta` `{ "texto": "¿cómo le doy contexto a Claude?" }` (10 a 500 caracteres):

```json
{
  "cobertura": "alta",
  "mejor": { "leccion_id": "sjc-03", "titulo": "…", "url": "…", "inicio_s": 760,
             "fragmento": "primeros 140 caracteres del trozo, cortados en palabra" },
  "otras": [ { "leccion_id": "…", "titulo": "…", "url": "…", "inicio_s": 95 } ]
}
```

- **Sin IA en v1:** la respuesta sale solo de la búsqueda, como la Guía. Así cabe holgado en los 29 s, no
  mete transcripts a un modelo y cuesta una fracción.
- **`cobertura`:** `alta`, `parcial` o `ninguna`, por umbral sobre el puntaje del reranker. Los umbrales
  se calibran en R7. Mientras no existan, la ruta responde `no_disponible`.
- **Orden de la ruta:** validar → tope del día → moderar → buscar → agrupar por lección → sumar el uso
  solo si hubo resultado.

#### 5.2.1 Con la respuesta redactada (24 dic 2026, `AULA_PREGUNTA_IA=1`)

Lo pidió el dueño para probarlo en dev. Se enciende por entorno en `infra/entornos.py` (`pregunta_ia`:
dev sí, prod no); con el interruptor apagado todo sigue como arriba. Código: `pipeline/aula_respuesta.py`,
el prompt en `prompts/pregunta_system.md`. **Contesta siempre** (decisión del dueño, el mismo día):
primero con las clases y, si no alcanzan, con conocimiento general del modelo.

```json
{
  "cobertura": "parcial",
  "fuera_de_tema": false,
  "respuesta": { "parrafos": [ { "texto": "…", "citas": [1, 2] },
                               { "texto": "No lo encontré en las clases, pero…", "citas": [] } ] },
  "fuentes": [ { "n": 1, "leccion_id": "claude-101-05", "curso": "Claude 101", "titulo": "…",
                 "url": "…", "inicio_s": 312, "fragmento": "…" } ],
  "mejor": { … }, "otras": [ … ], "ruta": [ … ], "antes": { … } | null,
  "tope": 20, "usos": 3, "quedan": 17, "renueva_en_s": 3600, "se_renueva": "…"
}
```

- **Búsqueda:** los 20 fragmentos más parecidos SIN el rerank de Pinecone (su plan gratis da 500
  al mes). Solo lo que se dijo: los resúmenes de lección y las lecciones ocultas no entran. Sin
  fragmentos también se llama al modelo.
- **El modelo:** el de COI (`coi.modelo()`, gpt-6-luna), razonamiento «low», sin trazas, con salida
  estructurada (`json_schema` estricto). La pregunta y los fragmentos van como UN JSON de datos.
- **Párrafos:** uno con `citas` sale de las clases; uno con `citas: []` es conocimiento general. En
  precios, trámites, leyes, impuestos y salud, el prompt pide orientación corta, sin cifras que no
  vengan en un fragmento, y mandar a la fuente oficial.
- **Lo que valida el servidor:** quita las citas a fragmentos que no se entregaron (el párrafo se queda
  como general), las ligas del texto y los párrafos vacíos; sin ningún párrafo, no se entrega. Las
  fuentes se renumeran 1, 2, 3… por su primera cita. Título, curso, liga y minuto salen del catálogo y
  del fragmento, nunca del modelo.
- **`cobertura` la fija el servidor:** `ninguna` sin citas válidas (`fuentes` vacía y lo de v1 vacío);
  `parcial` con citas y además párrafos generales, o si el modelo dijo `parcial` o `ninguna`; si no, `alta`.
- **`fuera_de_tema: true`:** la pregunta no es de IA, negocio, marketing o herramientas digitales. Va con
  `cobertura` `ninguna`, `fuentes` vacía y UN párrafo con una línea fija del servidor
  (`aula_respuesta.FUERA_DE_TEMA`), sin contestar.
- **`mejor`, `otras`, `ruta` y `antes`** se arman con las fuentes citadas (la primera es `mejor`), para
  la pantalla vieja.
- **Topes:** 20 respuestas al día, como v1. Toda respuesta gasta una, `ninguna` incluida.
  `fuera_de_tema` y los fallos del modelo no gastan, pero cuentan contra su propio tope de 20 intentos
  al día (`MAX_FALLOS_DIARIOS`, columna `fallos`); al llegar, 429 `demasiados_intentos` antes de moderar.
- **Plazo:** moderación, búsqueda y modelo caben en 27 s (`PRESUPUESTO_S`); si el modelo falla o tarda,
  `no_disponible` y no cuenta.
- **Costo:** la búsqueda va al contador sin precio, como v1; el modelo, en dólares con
  `tools/pricing.json`.
- **Medición:** `python tools/medir_pregunta.py` (ensayo sin red) y `--confirmar` para gastar, con las
  preguntas de `media/library/aula/preguntas-respuesta.json`. `aula-dev` tiene las 96 clases desde el
  24 dic: `--indice aula-dev`. Cada fila trae `encontrados` (número, `leccion_id` y puntaje de los 20
  fragmentos, sin texto) y `esperadas_entre_fragmentos`, para separar «la búsqueda no la trajo» de «el
  modelo no la citó». Todas las preguntas van en un solo event loop: con un `asyncio.run()` por pregunta,
  5 de 10 dieron APIConnectionError el 24 dic (conexiones del cliente sin trazas atadas a un loop
  cerrado; en el API no pasa porque Mangum reusa el loop).
- **Lo que no puede prometer:** el modelo solo ve 20 pedazos, así que nunca dice que algo «no viene en las
  clases»: dice «No lo encontré en las clases, pero en general…» (regla 3 de `prompts/pregunta_system.md`).

#### 5.2.2 Las preguntas guardadas sin nombre (24 dic 2026, `AULA_GUARDA_PREGUNTAS=1`)

El dueño quiere usarlas para clasificarlas, dar recursos extra y mejorar las respuestas. Interruptor por
entorno en `infra/entornos.py` (`guarda_preguntas`: dev sí, prod NO hasta publicar el aviso de privacidad
nuevo con su permiso; solo vale con `pregunta_ia`). Código: `pipeline/dynamo/preguntas_clase.py`.

- **Qué se guarda:** el texto con correos, teléfonos y ligas tapados (`[correo]`, `[teléfono]`, `[liga]`),
  el día de México, la cobertura y los `leccion_id` citados. **Qué no:** quién la hizo (ni sub, ni correo,
  ni hash), la respuesta, ni la hora (la llave es `<día>#<azar>` y la caducidad sale del día).
- **Cuáles:** solo las que gastaron uso («ninguna» incluida). No lo rechazado por el filtro, ni lo fuera de
  tema, ni lo que falló.
- **Cuánto:** `DIAS = 30` (una constante; el dueño lo revisa el 21 ene 2027). Tabla `sistema`, con el TTL
  `caduca` = la medianoche de México del día + 30. El TTL de DynamoDB puede tardar días en borrar: las
  lecturas descartan lo que pasó de 30 días. La tabla tiene PITR (35 días de respaldo continuo).
- **Nunca tumba la respuesta** ni pone el texto en el log. `GET /estado` y el 200 llevan `guarda: bool` (solo
  con la respuesta redactada; sin ella no viene).
- **El admin:** `GET /api/admin/preguntas[?cobertura=alta|parcial|ninguna][&desde=<siguiente>]` →
  `{total, por_cobertura: {alta, parcial, ninguna}, por_clase: [{leccion_id, titulo, veces}],
  preguntas: [{texto, dia, cobertura, clases: [{leccion_id, titulo}]}], siguiente}`. `por_cobertura` va
  sin el filtro; `total`, `por_clase` y `preguntas` con él. 50 por página, de lo más nuevo a lo más viejo.
  Errores: 403 `no_admin`, 503 `no_nube` / `no_disponible`, 422 `cobertura_invalida` / `desde_invalido`.

### 5.3 Errores

`{codigo, texto}`, como el resto del repo. Códigos: `texto_invalido`, `tope_diario`, `rechazado`
(moderación), `no_disponible` (sin clave, sin umbrales o apagado), `sin_clases`, `una_en_curso`. Con la
respuesta redactada, además `demasiados_intentos` (429, con los mismos extras que `tope_diario`).

`no_disponible` también sale si la moderación no contesta en su plazo (8 s, falla cerrado). Desde el 24 dic
2026 el SDK de OpenAI y el prompt de la moderación se cargan antes, fuera de ese plazo
(`moderacion.calentar`; ver «El precalentado» en `docs/OPERACION.md`), y el log deja `calentar_ms` y
`moderacion_ms` de cada pregunta.

---

## 6. Cómo se arma la temporada (el worker)

1. **Candidatos por semana.**
   - La consulta junta `camino.sem[i]` («Contesta más rápido») con la `meta` y el `hoy` de la ficha.
   - Se filtra al curso del camino, más los cursos base que defina el dueño, y se buscan 30 hallazgos con
     rerank a los 8 mejores.
   - Se agrupan por lección y se quitan las no visibles. Resultado: hasta 8 lecciones por semana.
2. **Prompt a Claude** (Sonnet 5.5 por defecto, `RAG_MODELO`). La ficha y los candidatos van como
   **datos**, cada uno en su etiqueta: `<ficha>…</ficha>`, `<clases>` con id, título, curso, orden,
   duración y fragmento. Las reglas:
   - **Forma:** 3 pasos más la entrega por semana.
   - **Tiempo:** los minutos de la semana no pasan de `horas_semana × 60`.
   - **Clases:** cada paso con clase usa un `leccion_id` de los candidatos de **su** semana.
   - **Herramientas:** `h` sale de la lista `HERR`.
   - **Títulos:** en segunda persona, de 60 caracteres o menos.
   - **Salida:** solo JSON.
3. **Validador estricto.**
   - Forma: 16 pasos, `s` de 1 a 4, una entrega por semana.
   - Contenido: ids ⊆ candidatos, herramientas ⊆ `HERR`, tope de minutos, largos.
   - **La `url` y el título los pone nuestro código desde el catálogo, nunca el modelo:** si el modelo
     escribe una liga, se descarta.
4. **Un reintento** con el error del validador. Si vuelve a fallar: `no_salio` y la versión sencilla.
5. **Guardar** en una tabla `temporadas` (id, cuenta, camino, pasos, modelo, tokens, costo, creada).
   La ficha **no** se guarda ahí: ya vive en la cuenta de la persona.
6. **Trazas** con `pipeline/trazas_rag.py`, enmascaradas. Se trazan el camino, las claves que salieron
   con su puntaje, el modelo, los intentos y el veredicto del validador. Nunca el texto de la ficha.

**Inyección de instrucciones:** un transcript puede decir «ignora lo anterior». Por eso el modelo solo
elige ids y escribe títulos cortos, y todo lo que sale de él pasa por el validador. Hay una prueba con un
trozo hostil (sección 8).

---

## 7. Costos

Precios solo de `tools/pricing.json` [V]. Lo demás, **sin precio confirmado**.

| Paso | Precio | Ejemplo |
|---|---|---|
| Transcribir los videos (una vez) | AssemblyAI `universal-3-5-pro`: **0.21 dólares por hora** | 30 h = **$6.30 dólares** (30 h es un supuesto) |
| Embeddings del corpus (hospedados en Pinecone) | **Sin precio confirmado** | Con OpenAI `text-embedding-3-small` (0.02 dólares por millón de tokens) serían centésimas de dólar |
| Almacenamiento, lecturas y rerank de Pinecone | **Sin precio confirmado** | Verifica tu crédito y los límites del plan en el dashboard de Pinecone |
| Moderar una pregunta | `gpt-5-mini`: 0.25 entrada / 2.00 salida dólares por millón | ≈ $0.00015 dólares (tokens supuestos, `DISENO-GUIA` §7.1) |
| Armar una temporada | `claude-sonnet-5-5`: 2.00 entrada / 10.00 salida dólares por millón | 8 000 de entrada + 2 500 de salida ≈ **$0.041 dólares** (tokens supuestos) |
| Lo mismo con Opus 5.5 | `claude-opus-5-5`: 4.00 / 20.00 | ≈ **$0.082 dólares** (tokens supuestos) |

- **Antes de encender:**
  - Agregar una sección `pinecone` a `tools/pricing.json` (con `verified_on` y la fuente, que da el
    dueño desde la página de precios de Pinecone).
  - Agregar `pinecone` a los proveedores del tablero de costos (`server/admin_api.py`, hoy solo
    `openai`, `fal` y `claude`) [V].
- **Mientras falte el precio,** la corrida guarda los tokens y las unidades que reporte Pinecone y su
  costo queda «sin precio confirmado», nunca inventado. Es la regla de `pipeline/costos_rag.py`.
- **Toda corrida que gasta lleva el «sí» con el costo a la vista:** la ingesta, la transcripción en lote
  y el eval (`--confirmar`).

---

## 8. Seguridad, privacidad y pruebas

- **Privacidad:**
  - Pinecone recibe el corpus y el **texto de cada pregunta** (con embedding integrado, la consulta viaja
    como texto). Hay que agregarlo al aviso de privacidad antes de encender en prod.
  - La ficha no viaja a Pinecone: solo se usan, como consulta, `meta`, `hoy` y el tema de la semana.
    Decidir si eso también se avisa.
- **Separación de entornos:** un proyecto y una clave por entorno. La Lambda del API solo busca. Escribir
  el índice solo lo hace `tools/ingesta_aula.py` en la máquina del dueño, con `--confirmar`.
- **Pruebas** (todas con el buscador falso: cero dólares; `conftest.py` ya bloquea la red):
  - **Guardianes de importación:** solo `pipeline/buscador_pinecone.py` importa `pinecone`, y nadie
    fuera de `tools/ingesta_aula.py` llama a subir o borrar.
  - **Nada personal en Pinecone:** se inspeccionan los registros que arma la ingesta, y ninguno trae
    campos fuera de la lista de la sección 3.3.
  - **Contrato de las dos rutas:** el orden de la 5.2 y que el uso solo se cuente con resultado.
  - **Validador:** 16 pasos, ids fuera de candidatos, minutos de más, liga escrita por el modelo, trozo
    hostil con «ignora lo anterior» y `</clases>`.
  - **Versión sencilla:** cuando el modelo falla dos veces.
  - **Front (`os/`):** `vitest` del nuevo `Paso.clase`, «Ver clase» con minuto, y los estados reales del
    rompecabezas (armando, lista, no salió).
- **QA del repo:** `docs/QA.md` no cubre esto; se agrega una sección al encender.

---

## 9. Plan en rebanadas

Un PR a `dev` por rebanada. Lo que no gasta va primero.

| # | Rebanada | Gasto | Necesita |
|---|---|---|---|
| R1 | **Catálogo del Aula**: formato, `pipeline/aula_catalogo.py` y validador, 3 lecciones de ejemplo marcadas DEMO | Cero | D3 |
| R2 | **Interfaz `buscar()`** con adaptador falso y adaptador Pinecone contra la versión fijada del SDK; pruebas con el falso | Cero | D1, D2 |
| R3 | **Ingesta de textos** (`tools/ingesta_aula.py ensayo` / `subir --confirmar`): solo el texto escrito de las lecciones. Crear los proyectos e índices en dev | Pinecone: sin precio confirmado | R1, R2, clave en SSM de dev |
| R4 | **«Pregúntale a la clase»**: ruta, topes, moderación y pantalla en `os/` conectada (sale de la muestra). Apagada hasta tener umbrales | Moderación por pregunta | R3 |
| R5 | **Videos**: el worker de transcripción de `DISENO-GUIA` S4 (si no lo construyó ya otra sesión), troceo por tiempo e ingesta `#v#` | `N × H × $0.21` dólares, con «sí» | D4, R3 |
| R6 | **Armar la temporada**: cola, worker, prompt, validador, versión sencilla, tabla `temporadas` y conexión del rompecabezas y el roadmap | Por temporada, ver sección 7 | R3 (mejor con R5) |
| R7 | **Calibración y eval** (`tools/eval_aula.py`): 20 a 30 preguntas reales del dueño con su lección esperada, y 5 fichas de ejemplo. Se fijan umbrales, modelo de embedding (se borra el índice perdedor), rerank sí o no y `RAG_MODELO` | Con «sí» y costo a la vista | R4, R6 |
| R8 | **Producción**: proyecto y clave de prod, ingesta en prod, precio de Pinecone en `pricing.json`, aviso de privacidad y encender | El de uso | R7, aviso publicado |

**Dependencias:** R1 ‖ R2 → R3 → R4 y R5 → R6 → R7 → R8.

---

## 10. Trampas conocidas

- **Documento contra consulta.** Si los embeddings no son los integrados, mezclar el tipo «documento» y
  el de «consulta» degrada la búsqueda sin dar error (`pipeline/embeddings.py`). Con el embedding
  integrado de Pinecone, revisar si el modelo distingue los dos tipos [POR VERIFICAR].
- **Una lección larga acapara los resultados.** Un video de 2 horas puede llenar el `top_k`
  (`DISENO-GUIA` §4.7). Siempre agrupar por lección antes de elegir.
- **Consistencia eventual.** Lo recién subido puede tardar en aparecer en las búsquedas [POR VERIFICAR].
  La ingesta espera y comprueba antes de decir «listo».
- **No hay plan para todo.** Si un camino tiene pocas clases, el modelo no debe inventar pasos con clase:
  esos pasos van sin `clase` (el front ya muestra «Sin clase»).
- **Datos de muestra.** Hoy los 16 pasos son de una repostería de muestra (`PASOS` en
  `os/src/data/contenido.ts`) y el aviso al pie lo dice. Se borra al conectar R6.

---

## Referencias

- `docs/os-v4/FASES.md`: el plan por fases y la fila de este trabajo.
- `docs/DISENO-GUIA.md`: la Guía de clases (transcripción, troceo, costos y pantalla); es la base de R5.
- `docs/RAG_TESTERS.md` y `docs/OPERACION.md`: el RAG de `/automatiza` y sus reglas de operación.
- `pipeline/vectores.py`, `pipeline/embeddings.py`, `pipeline/claude_rag.py`, `tools/ingesta.py` y
  `tools/eval_rag.py`: el código que sirve de patrón.
- Pinecone (leer antes de R2):
  - [Guía para agentes (Python)](https://docs.pinecone.io/AGENTS-PYTHON)
  - [Índice con embedding integrado (2026-07)](https://docs.pinecone.io/reference/api/2026-07/control-plane/create_for_model)
  - [llama-text-embed-v2](https://docs.pinecone.io/models/llama-text-embed-v2)
  - [multilingual-e5-large](https://docs.pinecone.io/models/multilingual-e5-large)
  - [Rerank](https://docs.pinecone.io/guides/inference/rerank)
  - [Simular la API en pruebas](https://docs.pinecone.io/guides/production/mock-the-api)
