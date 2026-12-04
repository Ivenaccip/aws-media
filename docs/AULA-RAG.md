# RAG del Aula — lo construido y en qué se aparta del handoff

Base: `docs/os-v4/HANDOFF-RAG.md` (rama `claude/zen-hamilton-2o4fus`, 3-dic-2026). Esto es la
rebanada de ingesta, con los videos como camino principal (la mayoría del corpus son videos,
unas 30 horas en la carpeta de OneDrive del dueño).

## El flujo (en la máquina del dueño)

```
catálogo  →  transcribir (AssemblyAI)  →  trocear  →  subir (Pinecone)  →  buscar
```

Todo con `python tools/ingesta_aula.py <paso>`; el docstring de la herramienta trae los comandos.
Lo que cuesta (`transcribir`, `subir`, `crear-indice`) es ensayo sin `--confirmar`.

| Pieza | Archivo |
|---|---|
| Catálogo y validador | `pipeline/aula_catalogo.py`, `media/library/aula/catalogo.json` (ejemplo: `catalogo.ejemplo.json`) |
| AssemblyAI para búsqueda | `pipeline/transcripcion.py` |
| Troceo por tiempo | `pipeline/aula_trozos.py` |
| Interfaz `buscar()` y motor falso | `pipeline/buscador.py` |
| Motor Pinecone (único que importa `pinecone`) | `pipeline/buscador_pinecone.py` |
| Herramienta | `tools/ingesta_aula.py` |
| Términos clave | `media/library/aula/terminos.txt` |
| Pruebas (cero red) | `tests/test_aula_rag.py` |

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

## Pendiente

- Precio de Pinecone en `tools/pricing.json`: el dueño dio las dimensiones de base de datos; faltan
  los nombres de los planes y la sección de inferencia (embedding y rerank).
- Piloto con 3 videos: falta `subir` y probar `buscar` con preguntas reales; en `catalogo.json`
  faltan las ligas reales y confirmar el curso («Bot de WhatsApp») y el título de la lección 3.
- Si los términos clave meten palabras que no se dijeron (ver «otro n8n»), pasar de una lista
  global a una por curso.
- Lo demás del handoff sigue igual: «Pregúntale a la clase» (R4), armar la temporada (R6), eval y
  umbrales (R7), producción (R8).
