# Migración de Aurora a DynamoDB (6 dic 2026)

La decisión está en [`FASES.md`](FASES.md) (Fase 1 · Lógica / back): el OS va con
Lambda + DynamoDB en modo bajo demanda, y Aurora se apaga junto con la app de
edición. Este documento es el mapa de la migración: qué pasa con cada tabla de
Aurora, cómo quedan las tablas en DynamoDB y en qué orden se hace.

Fuente del esquema: `pipeline/db.py` (`ESQUEMA`, 26 tablas, 150 funciones).

---

## 1. Las 26 tablas de Aurora y qué pasa con cada una

### A. Se migran: el OS las usa

| Tabla de Aurora | Qué guarda | Funciones en `db.py` | En DynamoDB va a |
|---|---|---|---|
| `usuarios` | id (sub de Cognito) y correo | — | `os-miembros` (el sub en la fila del miembro) |
| `invitaciones_miembros` | El export de Skool, una fila por correo: plan, categoría, precio, ingreso, estado `ok/revisar/excluido` | 18 (todo el invitador) | `os-miembros` |
| `invitaciones_envios` | Cada invitación o recordatorio mandado (paso 0 a 3, origen, resultado) | (en las 18) | `os-actividad` |
| `invitaciones_cargas` | Cada carga completa del export | (en las 18) | `os-sistema` |
| `invitaciones_interruptor` | Apagado / ensayo / activo, tope y frecuencia del bot | (en las 18) | `os-sistema` |
| `invitaciones_solicitudes` | Límite por IP de la página `/acceso` | (en las 18) | `os-sistema`, con caducidad automática. No se copia: dura un día |
| `coi_estado` | Usos de COI por día y el candado de «una a la vez» | 6 | `os-herramientas`. No se copia: se reinicia cada día |
| `biblioteca_mios` | Los prompts que cada persona guardó | 9 (con fijados) | `os-herramientas` |
| `biblioteca_fijados` | Su top 3, en orden | (en las 9) | `os-herramientas` |
| `clases` | El catálogo de clases del Aula (para el RAG) | 14 (con config) | `os-clases` |
| `clases_config` | Palabras clave de la transcripción | (en las 14) | `os-clases` |

### B. Se apagan con la app de edición: no se migran, se archivan

Van en la exportación final a S3 (paso M6) y después se borran con el clúster.

| Tabla | Por qué se va |
|---|---|
| `proyectos_gen`, `proyectos_editor`, `clip_versiones`, `cortes_versiones`, `nombres_editor` | Son de la app de edición de video |
| `monedero`, `monedero_movimientos` | El sistema de créditos se quita (ya estaba en Fase 1) |
| `costes` | El libro de costos de la app de edición. Ver D-M4 |
| `mix_campanas`, `mix_corridas` | MIX (publicidad automática) no está en la lista de herramientas del OS. Ver D-M1 |

### C. Se archivan y falta decidir: la ventana pública de `/automatiza`

| Tabla | Qué guarda |
|---|---|
| `automatiza_corridas`, `automatiza_contactos`, `automatiza_interruptor`, `automatiza_bajas`, `automatiza_envios` | Lo que la gente pidió en la ventana pública de octubre, sus correos con consentimiento, las bajas y lo ya mandado. 30 funciones |

Tienen un plazo de borrado que sigue sin decidir (`plazo_peticion` en
`SIN_DECIDIR`, `docs/OPERACION.md`). Ver D-M2.

### D. Nuevas: no existen en Aurora

| Qué | Dónde |
|---|---|
| Avance del OS: paso actual, ficha, medallas, estado (activo, enfriándose…) | `os-miembros` |
| Lo que hace cada miembro en el OS (para «Su historia» en el panel) | `os-actividad` |
| Mensajes R1 a R7: por aprobar e historial | `os-actividad` |
| Fotos del panel de administrador (los números, cada hora) | `os-sistema` |
| `temporadas` (planeada en `HANDOFF-RAG.md`, paso R6) | `os-herramientas` |

---

## 2. Cómo quedan en DynamoDB: 5 tablas

En DynamoDB cada fila tiene una **llave**: la llave principal dice de quién es
(«PK») y la secundaria ordena dentro de esa persona («SK»). Solo se puede buscar
rápido por llave, así que las llaves se eligen pensando en las preguntas que hace
la app.

| Tabla | Llave principal (PK) | Llave secundaria (SK) | Ejemplos de filas |
|---|---|---|---|
| `os-miembros` | correo (en minúsculas) | — | Una por persona: datos de Skool, sub de Cognito, avance, ficha, medallas |
| `os-actividad` | correo | fecha + tipo | `2026-12-06T18:02Z#INVITACION#0`, `…#PASO#4`, `…#MENSAJE#R3` |
| `os-herramientas` | sub de Cognito | tipo + id | `COI`, `PROMPT#<id>`, `PROMPT_CLAVE#<clave>`, `FIJADOS`, `TEMPORADA#<id>` |
| `os-clases` | id | — | `cl-1a2b3c4d`, más las filas candado `NUMERO#5`, `CLAVE#<clave>` y `CONFIG#<clave>` |
| `os-sistema` | tipo | fecha o id | `INTERRUPTOR#invitaciones`, `CARGA`, `IP#<hash>#<día>`, `CUPO#<día>`, `RESUMEN` |

**Índices extra** (para preguntar por algo que no es la llave):

- `os-miembros` → por sub de Cognito, para encontrar la fila desde el login.
- `os-actividad` → solo los mensajes **por aprobar** (un índice «disperso»: solo
  entran las filas que tienen ese campo, así que la cola se lee sin recorrer todo).

**Por qué 5 tablas y no una sola.** DynamoDB permite meter todo en una tabla con
llaves ingeniosas, que ahorra algo de dinero a gran escala. Con 1,200 miembros la
diferencia es de centavos de dólar y separar por tema es mucho más fácil de leer,
de respaldar y de arreglar.

**Las cinco:** modo bajo demanda, clase Standard, respaldo continuo (PITR) y, en
prod, protección contra borrado.

**Por qué el correo como llave del miembro.** El export de Skool llega por correo
y una persona existe antes de tener cuenta en Cognito. El sub se agrega a la fila
cuando entra por primera vez.

---

## 3. Los candados: lo que Postgres garantizaba y cómo se hace en DynamoDB

El código actual se apoya mucho en índices únicos y en «inserta solo si no
existe» para que dos clics simultáneos no hagan dos veces algo. Todo se puede
traducir:

| Lo que hoy garantiza Aurora | Cómo | En DynamoDB |
|---|---|---|
| El bot no manda dos veces el mismo paso a la misma persona | Índice único parcial `invitaciones_envios_bot_paso` + `ON CONFLICT DO NOTHING` | Escribir la fila `BOT#<paso>` con la condición «solo si no existe» |
| La página `/acceso` manda una clave por correo al día | Índice `invitaciones_envios_pagina_dia` | Fila `PAGINA#<día>` con la misma condición |
| COI: 3 usos al día y una sola respuesta en curso | `UPDATE … WHERE` atómico | Actualización con condición: suma 1 solo si no pasa del tope y el candado está libre o caducó |
| Guardar un prompt dos veces con el mismo clic no lo duplica | Índice único `biblioteca_mios_clave` | Transacción: el prompt y su fila `PROMPT_CLAVE#` con condición |
| No hay dos «Clase 5» vivas | Índice único `clases_vivas` | Fila candado `NUMERO#5`; archivar la clase la borra en la misma transacción |
| Cambios de estado sin pisarse (borrador → subiendo → subido) | `UPDATE … WHERE estado = … RETURNING` | Actualización con condición `estado = <el de antes>` |
| Límite por IP y borrado diario de lo viejo | Tabla + limpieza en cada solicitud | Fila con contador y caducidad (TTL): DynamoDB la borra sola, sin costo |
| «El export vigente» (lo visto desde la última carga completa) | `max(visto_en)` | La carga completa escribe `CARGA`; vigente = `visto_en` mayor o igual. Se leen las ~1,200 filas |
| Lo gastado hoy por el bot | `count(*)` del día | Contador `CUPO#<día>` que suma de forma atómica |

**Lo que DynamoDB no hace:** buscar por parecido (vectores), que ya vive en
Pinecone, y reportes libres en SQL, que se resuelven exportando a S3 cuando haga
falta.

---

## 4. El proceso, paso a paso

| Paso | Qué se hace | Quién | Se puede deshacer |
|---|---|---|---|
| **M0 · Inventario** | Contar filas y tamaño de cada tabla en dev y prod con `tools/aurora_inventario.py` (solo lee). Con eso se sabe qué hay que copiar de verdad | Dueño corre, Claude lee | No cambia nada |
| **M1 · Tablas nuevas** | Un stack de CDK con las 5 tablas en dev y los permisos de la Lambda. Aurora sigue igual | Claude escribe, dueño despliega | Sí: borrar el stack |
| **M2 · Código** | Un módulo nuevo con las mismas funciones que hoy usan los endpoints para lo que se queda (invitador, COI, biblioteca, clases), con los mismos nombres y argumentos, para que los endpoints no cambien. Se elige con `STATE_BACKEND=dynamo`, igual que hoy se elige `json` o `postgres`. Pruebas con un DynamoDB falso en memoria | Claude | Sí: `STATE_BACKEND=postgres` |
| **M3 · Copia** | `tools/aurora_a_dynamo.py`: lee cada tabla que se queda y la escribe en DynamoDB. Se puede correr varias veces sin duplicar, y con `--ensayo` solo cuenta. Primero en dev | Claude escribe, dueño corre | Sí: vaciar las tablas nuevas |
| **M4 · Cambio en dev** | `STATE_BACKEND=dynamo` en dev y probar todo: entrar, invitador en ensayo, COI, biblioteca, clases | Los dos | Sí |
| **M5 · Cambio en prod** | Una ventana corta, de noche: invitador en apagado → copia → comparar conteos → cambiar → encender. Con unas 400 filas la copia tarda segundos. Aurora queda prendida y quieta 1 o 2 semanas como respaldo | Dueño corre, Claude acompaña | Sí, pero lo escrito en DynamoDB después del cambio no regresa solo a Aurora |
| **M6 · Apagar** | Exportación final de Aurora a S3 (todas las tablas, también las archivadas), quitar la protección contra borrado y borrar el stack de la base (deja una instantánea). En el mismo paso, o en otro, se apaga la app de edición | Dueño, con confirmación | **No** |

Lo nuevo del OS (avance, actividad, mensajes, fotos del panel) no se migra: se
construye en Fase 1 sobre las tablas nuevas una vez que M4 funciona.

---

## 5. Qué falta para empezar

**Del dueño:**

1. **Correr el inventario** en prod y en dev, desde la raíz del repo, y pegar la salida:

   ```bash
   venv/Scripts/python tools/aurora_inventario.py
   ```

   ```bash
   venv/Scripts/python tools/aurora_inventario.py --stack aws-media-db-dev
   ```

2. **Decisiones:**

| # | Pregunta | Propuesta de Claude |
|---|---|---|
| D-M1 | ¿MIX (publicidad automática) se va con la app de edición? | Sí: no está en la lista de herramientas del OS |
| D-M2 | ¿El Asistente público de `/automatiza` vuelve a abrirse? | No por ahora: exportar sus tablas a S3, decidir el plazo de borrado y no migrarlas |
| D-M3 | ¿Imagen se queda en el OS? Hoy cobra créditos, que se quitan | Pendiente del dueño: si se queda, necesita un tope por persona como el de COI |
| D-M4 | ¿Quieres seguir viendo cuánto gasta cada herramienta de IA? | Sí, como un contador por mes en `os-sistema`. El libro viejo (`costes`) se archiva |

**De Claude, mientras tanto:** M1 y M2 se pueden escribir sin el inventario.
M3 necesita el inventario y las decisiones, para saber qué copiar.
