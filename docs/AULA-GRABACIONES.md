# Grabaciones en el panel del admin — diseño y handoff

Para la sesión que construye el panel de administrador del OS (`docs/os-v4/HANDOFF-ADMIN.md`).
Escrito el 8-dic-2026 desde la sesión del RAG del Aula. Este archivo vive en la rama
`claude/cool-feynman-zugc41`.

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

## La operación: la frontera entre los dos lados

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
   - Falta saber qué interfaz ofrece (API, Zapier o Make, extensión del navegador) para crear,
     programar y borrar posts.
   - También si el texto lo genera StickyHive o se le manda hecho.
   - Desde la sesión del RAG no se pudo leer su documentación.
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
