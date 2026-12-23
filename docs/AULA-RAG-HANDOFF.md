# HANDOFF — RAG de las clases del Aula (para seguir en otro chat)

Escrito el 7-dic-2026 al cerrar la conversación donde se construyó la ingesta. Léelo completo antes
de tocar código; después lee `docs/AULA-RAG.md` (decisiones y resultados) y `docs/SCHEMA.md`
(transcript canónico).

## Para pegar en el chat nuevo

> Lee `docs/AULA-RAG-HANDOFF.md` en la rama `claude/cool-feynman-zugc41` del repo
> `ivenaccip/aws-media` y seguimos con el RAG del Aula. Empieza por «Lo que sigue» (sección 6).

---

## 1. Qué es y dónde quedó

Un buscador sobre las clases del Aula (Skool): unas 30 horas de video más el texto de las
lecciones. Una pregunta devuelve «Clase X, desde el minuto 12:40» con su liga. El diseño original
es `docs/os-v4/HANDOFF-RAG.md`, que vive **solo en la rama `claude/zen-hamilton-2o4fus`** junto con
`docs/os-v4/FASES.md` y la app `os/`. Para leerlo sin cambiar de rama:

```bash
git show origin/claude/zen-hamilton-2o4fus:docs/os-v4/HANDOFF-RAG.md
```

**Estado:** la ingesta de punta a punta funciona en un piloto de 3 videos (Bot de WhatsApp 1–3):
transcribir, trocear, resumir, subir a Pinecone, buscar y evaluar. Del plan original quedan hechas
R1 (catálogo), R2 (interfaz `buscar()`), R3 (ingesta de texto) y R5 (videos), más una evaluación
chica. El 7 dic se sumó el generador del borrador del catálogo (`catalogo-borrador`); falta que el
dueño lo corra. Faltan R4, R6, R7 completa y R8 (sección 6).

**Rama:** `claude/cool-feynman-zugc41`, todo empujado. Las dos ramas (`cool-feynman` con el RAG y
`zen-hamilton` con `os/`) **no se han juntado**; R4 y R6 necesitan las dos.

## 2. Cómo se trabaja con el dueño (importante)

- **Todo lo real corre en la máquina del dueño**, no en la sesión en la nube: Windows con cmder,
  repo en `D:\aws-project`, venv de Python 3.10 en la raíz, ffmpeg en el PATH. Desde la nube no hay
  salida a Pinecone ni a OneDrive (las demás APIs no se han probado desde ahí). Tú escribes y pruebas el código con dobles; el
  dueño corre los comandos y pega la salida.
- **Comandos desde la raíz del repo**, cada uno en su propio bloque para copiar. En cmd no hay
  `export`: una variable va como línea dentro del `.env` (`notepad .env`), no como comando.
- **Claves solo en el `.env` de la raíz** (nunca en el chat, nunca en git): `ASSEMBLYAI_API_KEY`,
  `PINECONE_API_KEY` (proyecto de dev) y `OPENAI_API_KEY`. La herramienta también lee `.env.local`.
- **Videos:** carpeta de OneDrive `%OneDrive%\Pictures\Mate - FAI` (318 entradas), apuntada con
  `AULA_VIDEOS_DIR` en el `.env`. Muchos archivos `._*` son basura de Mac.
- **La app `os/`** se abre desde otra carpeta con `git worktree` (`D:\aws-os`, rama
  `claude/zen-hamilton-2o4fus`): `cd D:\aws-os\os` y `npm run dev`. En `D:\aws-project\os` solo quedó
  `node_modules` de cuando tenía la otra rama; ahí `npm run dev` truena.
- **Habla en español de Latinoamérica.** Cuando pida ideas: 90 % de cosas que no conoce.

### Reglas del repo que aplican aquí (CLAUDE.md)

- Precios **solo** de `tools/pricing.json`, escritos «$0.21 dólares por hora»; jamás «centavos».
  Free tier: «verifica tu crédito en el dashboard».
- Todo lo que cuesta muestra el costo antes y corre solo con `--confirmar`. Sin precio en
  `pricing.json`, no corre (así está `resumir`).
- Se transcribe UNA vez por lección (el transcript no se vuelve a pagar).

## 3. Lo construido

| Pieza | Archivo |
|---|---|
| Catálogo y validador (el contrato de cada lección) | `pipeline/aula_catalogo.py`, `media/library/aula/catalogo.json`, ejemplo `catalogo.ejemplo.json` |
| Cliente de AssemblyAI para buscar (no para cortar) | `pipeline/transcripcion.py` |
| Troceo por tiempo + línea de contexto + registro de resumen | `pipeline/aula_trozos.py` |
| Resumen, temas y contexto por lección (gpt-6-luna, HTTP directo) | `pipeline/aula_resumen.py` |
| Interfaz `buscar()`, motor falso y la ruta en el curso (`ruta_por_curso`) | `pipeline/buscador.py` |
| Motor Pinecone (el ÚNICO archivo que importa `pinecone`; una prueba lo vigila) | `pipeline/buscador_pinecone.py` |
| La herramienta que corre el dueño | `tools/ingesta_aula.py` |
| Términos clave de AssemblyAI (hoy una sola lista global) | `media/library/aula/terminos.txt` |
| Preguntas de prueba para `evaluar` | `media/library/aula/preguntas.json` |
| Borrador del catálogo desde los nombres de los videos (no los abre) | `pipeline/aula_borrador.py` |
| Pruebas (cero red, todo con dobles): 158 pasan en Python 3.10 | `tests/test_aula_rag.py`, `tests/test_aula_borrador.py`, `tests/test_aula_loom.py` |
| Decisiones y resultados | `docs/AULA-RAG.md` |

Fuera de git (en la máquina del dueño): `media/library/aula/transcripts/` (los canónicos, que
costaron) y `media/library/aula/resumenes/` (los resúmenes, editables a mano).

### Los comandos

```
python tools/ingesta_aula.py videos                    # lista la carpeta (no pide catálogo)
python tools/ingesta_aula.py catalogo-borrador [--reemplazar]   # propone el catálogo; nunca pisa catalogo.json
python tools/ingesta_aula.py validar                   # catálogo + archivos
python tools/ingesta_aula.py transcribir [--confirmar] # AssemblyAI; sin --confirmar es ensayo con costo
python tools/ingesta_aula.py trocear [--muestra N]     # gratis: reporte de trozos
python tools/ingesta_aula.py resumir [--rehacer] [--confirmar]   # OpenAI gpt-6-luna
python tools/ingesta_aula.py probar-pinecone --confirmar         # prueba de punta a punta
python tools/ingesta_aula.py crear-indice --confirmar
python tools/ingesta_aula.py subir [--confirmar]
python tools/ingesta_aula.py buscar "pregunta" [--curso X] [--corte 0.3]   # directa + ruta en el curso
python tools/ingesta_aula.py evaluar [--corte 0.3]     # preguntas.json: lugar, minuto, controles y ruta
```

`--solo id1,id2` limita cualquier paso. Después de `subir`, esperar ~10 s antes de buscar:
Pinecone aplica las escrituras en segundo plano.

### Cómo está montado Pinecone

- SDK `pinecone==10.3.0`, **índice con esquema** (no el «legacy Records API»): índice `aula-v1`,
  namespace `clases`, AWS us-east-1, campo `texto` con embedding integrado `llama-text-embed-v2`.
  El modelo de embedding no se puede cambiar después de crear el índice.
- La búsqueda de documentos no trae rerank integrado: va una segunda llamada,
  `pc.inference.rerank` con `bge-reranker-v2-m3` (tope de 1024 tokens por pregunta + documento; los
  trozos andan en ~400).
- **Registro** (`aula_trozos.CAMPOS_REGISTRO`): `_id`, `texto`, `leccion_id`, `tipo`, `inicio_s`,
  `fin_s`, `version_corpus`. Nada de la persona, ni la liga, ni el título: la liga sale del
  catálogo al responder, así que pasar de Skool a Loom es editar el catálogo sin volver a subir.
- **Claves:** `<id>#v#<n>` (video), `<id>#t#<n>` (texto escrito), `<id>#r#0` (resumen). `subir`
  primero sube lo nuevo y después borra lo sobrante con el prefijo `<id>#`.
- **Texto embebido:** `Curso: … · Lección N: título` + `Contexto: …` (si hay resumen vigente) + lo
  que se dijo. `Hallazgo.cuerpo` quita encabezado y contexto: el alumno solo ve lo que se dijo.

### Decisiones que ya se tomaron (no reabrir sin motivo)

1. **Transcribir en la máquina del dueño**, no con un worker en la nube: los videos ya están en su
   OneDrive. Por eso el catálogo usa `archivo` (ruta relativa) y no `clase_id`.
2. **Perfil de AssemblyAI para buscar:** `universal-3-5-pro`, `language_code: "es"`, sin muletillas,
   jerga en inglés tal cual, `keyterms_prompt` opcional (+$0.05 dólares por hora: $0.26 en total).
   El id de la transcripción se anota en `_pendientes.json` ANTES de esperar (retoma sin pagar dos
   veces) y la petición que crea la transcripción no se reintenta a ciegas (`EnvioIncierto`).
3. **Troceo:** se juntan segmentos del canónico hasta 1200–2000 caracteres (~1 minuto de clase),
   con solape de un segmento; una cola de menos de 400 se funde con el anterior. Un texto embebido
   de más de 2800 caracteres truena: nunca se corta en silencio.
4. **Embedding de Pinecone `llama-text-embed-v2` + rerank `bge-reranker-v2-m3`.** El handoff
   original proponía comparar contra `multilingual-e5-large`; con los resultados del piloto no
   ha hecho falta.
5. **Resumen y contexto («Contextual Retrieval») con gpt-6-luna (antes gpt-5-mini), una llamada por lección, sin Batch
   API** (el dueño lo pidió así: es barato y se ve al momento). La llamada devuelve resumen, temas
   (palabras clave cortas) y una línea de contexto por trozo, con salida JSON estricta. Cada
   contexto va amarrado a la `huella` (sha1) de su trozo: si el troceo cambia, el resumen se ignora
   con aviso hasta volver a correr `resumir`. Un tema largo se quita con aviso, no tumba la lección.
   Se usa HTTP directo y no el SDK porque `pipeline/llm.py` parchea el SDK con Langfuse para todo el
   proceso. Modelo cambiable con `AULA_RESUMEN_MODELO` (tiene que tener precio en `pricing.json`).

## 4. Resultados del piloto (3 videos, 0.79 h)

- **Transcripción:** unos $0.20 dólares; 1641, 3201 y 3456 palabras. Troceo: 42 trozos.
- **Resumir:** menos de $0.01 dólares por las 3 lecciones (costo real, con la tarifa de
  `pricing.json`). Estimado para 30 h: menos de $1 dólar.
- **`evaluar` sin resumen → con resumen** (6 preguntas + 2 de control):

  | | Sin resumen | Con resumen |
  |---|---|---|
  | Lección correcta en primer lugar | 4/6 | **6/6** |
  | Entre los 3 primeros | 6/6 | 6/6 |
  | Minuto a ±1 min | 5/5 | 4/5 |
  | Acierto más bajo | 0.707 | **0.898** |
  | Control más alto | 0.005 | 0.005 |

  El minuto que falló («¿Qué es Builder Bot Cloud?») salió en 2:06; el 0:15 esperado lo puse yo
  aproximado y probablemente está mal (en 2:06 la clase retoma la herramienta).
- **Cuidado al leer esto:** son 6 preguntas escritas conociendo las clases. Sirven para saber que
  la tubería funciona, no para fijar umbrales.

### Lo que se aprendió

- **La transcripción se equivoca en nombres propios y los errores se propagan al resumen:** «otro
  n8n» en una clase que no es de n8n (posible término clave mal aplicado), «LitSale» (¿Leadsales?),
  «$8–10 USDT», «la herramienta de Thomas». El dueño tiene que revisar los resúmenes antes de subir.
- **La lista global de términos clave puede meter palabras que no se dijeron.** Conviene una lista
  por curso antes de transcribir las 30 horas.
- **Quedan muletillas** («este», «agarrar y») aunque el prompt pide quitarlas; no dañan la búsqueda.
- **Las preguntas de los alumnos quedan junto con la respuesta** en la transcripción de las clases
  en vivo: buen material para buscar.

## 5. Datos del piloto por confirmar (dueño)

- Que revisó los resúmenes de `media/library/aula/resumenes/` («LitSale», «USDT», «Thomas»; Claude y
  Stripe en la lección 3). Se corrigen los textos de `resumen`, `temas` o `contexto`; nunca `clave`
  ni `huella`. Después: `subir --confirmar`.
- El minuto real de «¿Qué es Builder Bot Cloud?» para corregir `preguntas.json`.
- En `catalogo.json`: el título de la lección 3 («Builder Bot: página web») y las ligas reales
  (hoy `https://www.skool.com/POR-LLENAR-…`). El curso ya se llama «Vende 24/7 en WhatsApp»
  (dicho por el dueño el 8-dic; la carpeta dice «Bot WPP»).
- **Familias de cursos** (`"familias"` en `catalogo.json`, decisión 8 de `docs/AULA-RAG.md`): el
  8-dic el dueño dio Fundamentos (Prompting → Flash Básico; la tercera sección no está subida),
  Claude, Marketing (v2.0 → Marketing con IA → Blotato) y Automatizaciones (empieza con el de
  WhatsApp). Faltan Empieza aquí, Onboarding y Onboarding Pro NEO: los dice el dueño. No lo
  inventes: mientras falten, van al final por orden alfabético y la ruta lo avisa.

## 6. Lo que sigue (en este orden)

0. **Subir las clases a Loom** (construido el 7-dic: `subir-loom`, decisión 7 de
   `docs/AULA-RAG.md`). Falta la primera corrida real: el dueño activa el token de API del MCP de
   Atlassian, llena `ATLASSIAN_EMAIL`, `ATLASSIAN_API_TOKEN` y `LOOM_SITIO` en su `.env`, arma su
   lista con `subir-loom --crear-lista --excluir "Carpeta"…` (el 8-dic eligió dejar fuera
   «Empieza aquí FIX», «Grabaciones», «Listo Skool - ChatGPT», «Listo Deepseek», «Listos Gemini
   Skool», «Marketing con IA Listos», «Notebook LM Listo» y «Zero Listos»), la revisa, arma el
   catálogo con `catalogo-borrador --lista` (la misma lista decide qué entra al RAG) y corre
   `subir-loom --lista --confirmar`. Luego decidir la visibilidad final y cuándo pasar la liga de
   Loom al catálogo.

1. **Borrador del catálogo: construido el 7 dic; falta que el dueño lo corra.**
   `python tools/ingesta_aula.py catalogo-borrador` lee la carpeta como `videos` (salta `._*`, no abre
   los archivos) y escribe `media/library/aula/catalogo.borrador.json` (fuera de git), **nunca encima
   de `catalogo.json`**. Las reglas están en el docstring de `pipeline/aula_borrador.py`:
   - Las lecciones del catálogo van primero y sin cambios; un video nuevo de una carpeta que ya tiene
     lección toma ese curso («Bot WPP» → «Bot de WhatsApp»).
   - Del nombre salen `orden` y `titulo` (`FIA_WPP_4_Conexion API.mp4` → 4, «Conexion API»); el id es
     la carpeta más el orden (`bot-wpp-04`), sin repetir ninguno; la liga queda en `POR-LLENAR`.
   - **Lo dudoso no entra a `lecciones`:** va a `revisar` con sus motivos y su fila propuesta (vacíos,
     sueltos en la raíz, «BORRAR», sin número, «11y12», mismo curso y número, o mismo título como
     «Veo 3.1» y «Veo_3.1»). El dueño decide cada uno: copia la `propuesta` a `lecciones` o la quita.
   - Después: `python tools/ingesta_aula.py --catalogo media/library/aula/catalogo.borrador.json validar`
     y pasar a `catalogo.json` lo que esté bien. Lo que el dueño corrija a mano en el borrador se
     pierde si lo vuelve a generar con `--reemplazar`.
2. **Términos clave por curso.** Hoy `terminos.txt` es global. Pasar a uno por curso (por ejemplo
   `media/library/aula/terminos/<curso>.txt`, con la lista global como base) y pedirle al dueño los
   nombres reales de marcas y herramientas de cada curso (Leadsales, si era eso).
3. **Transcribir, resumir y subir el resto** (lo corre el dueño, por tandas con `--solo`). Con la
   tarifa de `pricing.json`: 30 h × $0.26 dólares por hora = **$7.80 dólares** de AssemblyAI con
   términos clave, más menos de $1 dólar de OpenAI. Pinecone: sin precio confirmado.
4. **Precio de Pinecone en `tools/pricing.json`.** El dueño mandó capturas con las dimensiones de
   base de datos (sin nombres de columnas); faltan los nombres de los planes, la cuota mensual y la
   sección de Inference (embedding y rerank). Hasta entonces todo dice «sin precio confirmado».
5. **R7, evaluación y umbrales:** 20 a 30 preguntas REALES de alumnos con su lección esperada en
   `preguntas.json` (y varias de control). Fijar los umbrales de `cobertura` (`alta` / `parcial` /
   `ninguna`). Primera pista: los aciertos quedaron en ≥ 0.898 con contexto, los controles en ≤ 0.005,
   y sin contexto un acierto en segundo lugar sacó 0.435, así que un corte alrededor de 0.3 tiene
   margen. Si se compara otro modelo de embedding, es otro índice (el modelo no se cambia en uno
   existente). Ese corte ya existe como `buscador.CORTE` (0.3, `--corte` en `buscar` y
   `evaluar`) y decide qué entra a la ruta en el curso; agrega `ruta_esperada` a las preguntas
   que contesten varias lecciones seguidas.
6. **R4, «Pregúntale a la clase»** (contrato en §5.2 del handoff original): `POST /api/os/pregunta`,
   10–500 caracteres, sin IA en v1 (solo búsqueda), respuesta con `cobertura`, `mejor` (lección,
   título, url, `inicio_s`, fragmento de 140 caracteres), `otras` y, desde el 8-dic, `ruta` (y
   `antes`, opcional) con la forma de la decisión 8 de `docs/AULA-RAG.md`. Orden: validar → tope del día
   (20 por persona, día de México) → moderar → buscar → agrupar por lección → sumar el uso solo si
   hubo resultado. Sin umbrales responde `no_disponible`. Necesita la clave de Pinecone de dev en el
   servidor (SSM) y juntar las dos ramas para conectar la pantalla de `os/`.
7. **Grabaciones en el panel del admin** (pedido el 8-dic): subir una grabación nueva (RAG + Loom +
   post con StickyHive), sustituirla o eliminarla. El panel lo hace la sesión del admin con el
   handoff que se le pasó; **la lógica vive de este lado** (`pipeline/`), la misma para el panel y
   para la herramienta. Diseño, pasos y decisiones abiertas: `docs/AULA-GRABACIONES.md`.
8. **R6 (armar la temporada) y R8 (producción):** proyecto y clave de Pinecone de prod, ingesta en
   prod, aviso de privacidad. Ver §6 y §9 del handoff original.

Aparte: 3 pruebas del repo fallan desde antes y no son del RAG (dos usan fechas fijas que ya
pasaron y una depende de la precisión de `sum` en Python 3.13).

## 7. Trampas

- **Una lección larga acapara los resultados:** siempre `mejor_por_leccion` (la directa) o
  `ruta_por_curso` (la ruta) antes de mostrar, nunca los trozos crudos. A `ruta_por_curso` pásale
  `libres=orden.libres`: sin eso, las familias sin lugar fijo salen en el orden en que están
  escritas y no por cuál contesta mejor.
- **Ordenar por curso sin corte sube basura a la cabeza:** el corte va antes de reordenar
  (`ruta_por_curso` ya lo hace así).
- **Si una lección entra por su resumen**, el minuto y el fragmento salen del mejor trozo de esa
  lección (`_para_mostrar` en la herramienta); el resumen no es prueba de nada.
- **Correr un comando desde `tools/` o en la otra rama** da «no se encontró» o errores raros:
  siempre `D:\aws-project` y rama `claude/cool-feynman-zugc41`.
- **OneDrive «a petición»:** `videos` solo lee nombres y tamaños para no forzar descargas;
  `transcribir` sí abre el archivo (lo descarga si no está local).
- **Comandos de una línea con Python en cmd:** comillas dobles por fuera, simples por dentro, y
  nada de `%` (cmd lo expande).
- **Lo recién subido tarda unos segundos** en salir en la búsqueda (comprobado con `probar-pinecone`).
