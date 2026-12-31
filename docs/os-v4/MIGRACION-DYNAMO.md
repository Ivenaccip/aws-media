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
| `monedero`, `monedero_movimientos` | El sistema de créditos se **apaga** (el código no se borra). Sus tablas quedan en S3 como punto de evaluación por si se retoma |
| `costes` | El libro de costos de la app de edición va a S3. La observabilidad de costos de IA sigue (D-M4) |
| `mix_campanas`, `mix_corridas` | MIX como está hoy se va. La publicidad puede volver más simple sobre Blotato, sin estas tablas (D-M1) |

### C. Se archivan y falta decidir: la ventana pública de `/automatiza`

| Tabla | Qué guarda |
|---|---|
| `automatiza_corridas`, `automatiza_contactos`, `automatiza_interruptor`, `automatiza_bajas`, `automatiza_envios` | Lo que la gente pidió en la ventana pública de octubre, sus correos con consentimiento, las bajas y lo ya mandado. 30 funciones |

**Decidido (6 dic 2026):** `/automatiza` no se vuelve a abrir; sus tablas van a S3
y no se migran. El plazo de borrado sigue sin decidir (`plazo_peticion` en
`SIN_DECIDIR`, `docs/OPERACION.md`) y se decide después.

### D. Nuevas: no existen en Aurora

| Qué | Dónde |
|---|---|
| Avance del OS: paso actual, ficha, medallas, estado (activo, enfriándose…) | `os-miembros` |
| Lo que hace cada miembro en el OS (para «Su historia» en el panel) | `os-actividad` |
| Mensajes R1 a R7: por aprobar e historial | `os-actividad` |
| El último resultado del panel de administrador (se calcula al abrir, sin tarea programada: D-H5 en `HANDOFF-ADMIN.md`) | `os-sistema` |
| `temporadas` (planeada en `HANDOFF-RAG.md`, paso R6) | `os-herramientas` |
| Las preguntas de «Pregúntale a la clase», sin nombre y 30 días (24 dic 2026, solo con `AULA_GUARDA_PREGUNTAS=1`: dev y prod; `pipeline/dynamo/preguntas_clase.py`) | `os-sistema`, con caducidad automática |
| Las palabras del «Diccionario de la IA» de `/temario` (27 dic 2026; `pipeline/dynamo/diccionario.py`). Se cargan con `tools/diccionario_a_tabla.py`; en el repo queda una copia de respaldo | `os-sistema` |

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
| `os-sistema` | tipo | fecha o id | `INTERRUPTOR#invitaciones`, `CARGA`, `IP#<hash>#<día>`, `CUPO#<día>`, `RESUMEN`, `PREGUNTA_CLASE` + `<día>#<azar>`, `DICCIONARIO` + `PALABRA#<id>` o `FAMILIAS` |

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

**Cómo llega el sub (OS·78).** Con `OS_BACKEND=dynamo`, el middleware de login
(`server/auth.py`) llama a `pipeline/dynamo/cuentas.guardar_sub(correo, sub)` la primera
vez que ve a una persona en cada contenedor, solo si el id_token trae el correo
verificado. Escribe solo `sub` (y `correo` si la fila es nueva: una cortesía o el dueño,
que no vienen en el export); si otra fila tenía ese sub, se lo quita. Si DynamoDB falla,
el login sigue y el log no lleva ni el correo ni el sub. La copia desde Aurora (M3/M5)
sigue llenando el sub de quien ya tenía cuenta; el login cubre las cuentas nuevas.

---

## 3. Los candados: lo que Postgres garantizaba y cómo se hace en DynamoDB

El código actual se apoya mucho en índices únicos y en «inserta solo si no
existe» para que dos clics simultáneos no hagan dos veces algo. Todo se puede
traducir:

| Lo que hoy garantiza Aurora | Cómo | En DynamoDB |
|---|---|---|
| El bot no manda dos veces el mismo paso a la misma persona | Índice único parcial `invitaciones_envios_bot_paso` + `ON CONFLICT DO NOTHING` | Escribir la fila `BOT#<paso>` con la condición «solo si no existe» |
| La página `/acceso` manda una clave por correo al día | Índice `invitaciones_envios_pagina_dia` | Fila `PAGINA#<día>` con la misma condición |
| COI: con cuenta sin tope, sin cuenta 3 al día por dispositivo (31-dic-2026), y una sola respuesta en curso | `UPDATE … WHERE` atómico | Actualización con condición: suma 1 solo si no pasa del tope y el candado está libre o caducó |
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
| **M1 · Tablas nuevas** | Stacks `aws-media-os-dev` y `aws-media-os` (`infra/stacks/estado_os.py`) con las 5 tablas; las Lambdas del API y del invitador reciben el prefijo (`OS_TABLAS`) y permiso solo sobre las tablas de su entorno. Aurora sigue igual | Claude escribe, dueño despliega | Sí: borrar el stack (en dev se lleva las tablas; en prod quedan, con protección) |
| **M2 · Código** | `pipeline/dynamo/` con las mismas 40 funciones que hoy usan los endpoints para lo que se queda (invitador, COI, biblioteca, clases), con los mismos nombres y argumentos, para que los endpoints no cambien. Se elige con `OS_BACKEND=dynamo`, que mueve **solo** esas funciones: la app de edición sigue en Aurora con `STATE_BACKEND=postgres` hasta M6. Pruebas con un DynamoDB falso en memoria (moto) | Claude | Sí: quitar `OS_BACKEND` |
| **M3 · Copia** | `tools/aurora_a_dynamo.py`: lee las 9 tablas que se copian, arma las filas con el mismo diseño de llaves que usa la app y las compara con lo que ya hay. Sin `--ejecutar` solo compara (el ensayo, y también la comparación de conteos de M5); con `--ejecutar` deja DynamoDB igual a Aurora y lo comprueba al final. Correrla dos veces deja lo mismo. Se niega si ve que la app ya escribe en DynamoDB. Primero en dev | Claude escribe, dueño corre | Sí: vaciar las tablas nuevas |
| **M4 · Cambio en dev** | `os_dynamo=True` en `DEV` (`infra/entornos.py`) y deploy de dev: pone `OS_BACKEND=dynamo` en sus Lambdas. Probar todo: entrar, invitador en ensayo, COI, biblioteca, clases | Los dos | Sí: volver a `False` y desplegar |
| **M5 · Cambio en prod** | Una ventana corta, de noche: invitador en apagado → copia → comparar conteos → cambiar → encender. Con unas 400 filas la copia tarda segundos. Aurora queda prendida y quieta 1 o 2 semanas como respaldo | Dueño corre, Claude acompaña | Sí, pero lo escrito en DynamoDB después del cambio no regresa solo a Aurora |
| **M6 · Apagar** | Exportación final de las 26 tablas a S3, una carpeta con fecha y un archivo por tabla, para tenerlas guardadas (créditos y `/automatiza` incluidos). Luego quitar la protección contra borrado y borrar el stack de la base (deja una instantánea). En el mismo paso, o en otro, se apaga la app de edición | Dueño, con confirmación | **No** |

Lo nuevo del OS (avance, actividad, mensajes, el último resultado del panel) no se migra: se
construye en Fase 1 sobre las tablas nuevas una vez que M4 funciona.

### Los comandos, en orden (dev primero)

Desde la raíz del repo, en la máquina del dueño. Cada paso se puede repetir.

1. **Tablas (M1).** Ver qué crea y crearlas:

   ```bash
   cd infra && npx cdk --app "python app_dev.py" diff aws-media-os-dev
   ```

   ```bash
   cd infra && npx cdk --app "python app_dev.py" deploy aws-media-os-dev
   ```

   Después, el deploy del API de dev (`aws-media-api-dev`) para que sus Lambdas reciban
   `OS_TABLAS` y el permiso sobre las tablas. Todavía no cambia nada: `os_dynamo` sigue en
   `False`.

2. **Ensayo de la copia (M3).** Solo lee Aurora y compara; no escribe:

   ```bash
   venv/Scripts/python tools/aurora_a_dynamo.py --entorno dev
   ```

   Dice cuántas filas leyó de cada tabla y, por tabla de DynamoDB, cuántas son nuevas,
   cuántas cambian y cuántas sobran. Si avisa de un correo con dos cuentas, se copia la más
   reciente.

3. **Copia (M3):**

   ```bash
   venv/Scripts/python tools/aurora_a_dynamo.py --entorno dev --ejecutar
   ```

   Al terminar vuelve a leer y dice «Comprobado: DynamoDB tiene exactamente las N filas de
   Aurora». Si no, dice cuáles quedaron distintas y sale con error.

4. **Cambio en dev (M4).** `os_dynamo=True` en `DEV` (`infra/entornos.py`, ya puesto el 7 dic
   2026). Las Lambdas corren la imagen de Docker, así que el código de `pipeline/dynamo/` tiene
   que llegar a `dev` (PR) para que CI publique `dev-<sha>`. Luego, desde `infra/`, con el sha
   de ese commit de `dev`:

   ```bash
   set "PATH=D:\aws-project\venv\Scripts;C:\Program Files\nodejs;%PATH%" && set "IMAGE_TAG=dev-<sha>" && npx cdk --app "python app_dev.py" deploy aws-media-api-dev aws-media-jobs-dev --require-approval never & set "IMAGE_TAG="
   ```

   Justo antes, la copia otra vez (`--ejecutar`): si nada cambió en Aurora dice «no hay nada
   que copiar». Probar: entrar, invitador en ensayo, COI, biblioteca y clases.

5. **Prod (M5),** en la ventana: invitador en apagado → `--entorno prod` (ensayo) →
   `--entorno prod --ejecutar` → `os_dynamo=True` en `PROD` → deploy → encender.

**Qué no se copia y por qué:** `coi_estado` (se reinicia cada día),
`invitaciones_solicitudes` (dura un día) y la columna `usuarios.slots` (el cupo de
proyectos de la app de edición). Las tres van en la exportación de M6.

**La exportación de M6 (OS·79).** `tools/aurora_exportar.py` exporta **todas** las tablas
de la base (las 26 de `pipeline/db.py`, y avisa si hay más o menos):

```bash
venv/Scripts/python tools/aurora_exportar.py --entorno dev
```

```bash
venv/Scripts/python tools/aurora_exportar.py --entorno dev --ejecutar
```

- Solo hace SELECT. Cada fila sale como `to_jsonb(fila)::text`, el JSON que arma Postgres,
  en el orden de la llave primaria. Una fila de más de 1 MB (el corte del Data API) se lee
  en trozos.
- Primero lee todo y cuenta cada tabla antes y después. Si algo cambió mientras leía, no
  escribe nada: en S3 nada se borra y una carpeta a medias se quedaría.
- Escribe `respaldos/aurora/<fecha>/<tabla>.jsonl`, un archivo por tabla (también las vacías),
  y al final `manifiesto.json` con filas, bytes, sha256, llave y columnas. Sin manifiesto, la
  carpeta no está completa. Nada se pisa (`IfNoneMatch`) y `respaldos/` está cerrado al CDN.
- En pantalla solo salen conteos. Con prod solo ensaya (regla del 9 dic: solo dev).
- En dev ya se corrió: `respaldos/aurora/2026-12-09T155234Z/`, 26 tablas y 126 filas.

**Verificar el respaldo antes de borrar Aurora (OS·79b).** Solo lee. Sin fecha, toma el más
reciente:

```bash
venv/Scripts/python tools/aurora_exportar.py --entorno dev --verificar
```

1. Contra su manifiesto: baja cada archivo y revisa bytes, sha256, número de filas y que cada
   línea sea un objeto JSON. Tampoco puede faltar ni sobrar ningún archivo.
2. Contra Aurora de hoy: la vuelve a leer como al exportar y compara el sha256 de cada tabla.
   Si algo cambió desde el respaldo, dice qué tabla y pide respaldar otra vez antes de
   borrarla. Con `--solo-s3` se salta este paso (sirve cuando Aurora ya no existe).

Termina en «VERIFICADO» y código 0 solo si todo cuadra. Es requisito de OS·81.

Corrido en dev el 9 dic 2026 sobre `2026-12-09T155234Z`: 26 tablas y 126 filas cuadran, y
salió «VERIFICADO» contra Aurora de hoy.

**Diferencias a propósito con Aurora** (las pruebas de paridad las conocen):

- El correo del miembro queda en minúsculas.
- El cupo diario del invitador y el límite por IP de `/acceso` son exactos; en Aurora se
  podían pasar por uno en un empate.
- En clases, una carrera por el mismo número al editar o restaurar responde «número
  repetido» por otro camino. El API responde lo mismo.

### Lo que todavía usa Aurora después del cambio (resolver antes de M6)

`OS_BACKEND=dynamo` mueve las 40 funciones del OS. Lo demás sigue en Aurora. Decisiones
del dueño (7 dic 2026):

| Qué sigue en Aurora | Qué se hace |
|---|---|
| **Altas** (`tools/usuarios.py alta`: `usuarios`, créditos y `slots`) y la **cortesía del invitador** (`invitaciones_cortesia_abonada`) | Se resolvían con la conexión de Zapier (§8), que nunca se conectó; desde el 16 dic 2026 las altas llegan por StickyHive y solo crean o completan la fila de `miembros` (§8, `HANDOFF-ADMIN.md` §9): la invitación oficial va en prod. En dev no hay altas. **Hecho en código (OS·45):** con `creditos=False` en `DEV` (`CREDITOS=apagados` en el API, los workers y el invitador), `alta` es solo Cognito y deja el sub en `miembros` (`cuentas.guardar_sub`), sin `usuarios`, sin cortesía y sin slots; `adoptar` y `slots` se niegan; `_cortesia` del invitador ya no consulta `monedero_movimientos`. **OS·73:** sin créditos, `tools/usuarios.py alta` ya no pide los ARN de Aurora, el envío manual se anota en DynamoDB con `OS_BACKEND=dynamo` aunque no haya base, y `lista` no pide saldos |
| **Panel de admin actual** (`server/admin_api.py`: saldos, usuarios, costos) | `monedero`, `monedero_movimientos` y `usuarios` van a S3. El panel nuevo lo define el dueño después |
| **Registro de costos** (tabla `costes`) | Ver «Los costos de IA sin Aurora», abajo |
| **Imagen** (cobra créditos) | Se apaga con los créditos (D-M3). Antes, lo creado queda respaldado en S3 con su miembro e identificador: ver «Lo que se creó con Imagen», abajo |
| **Edición, MIX y `/automatiza`** | Se van apagando en dev. **Hecho en código (OS·75/76):** `app_vieja=False` en `DEV` (`infra/entornos.py`) pone `APP_VIEJA=apagada` en el API, el worker, Fargate y el worker público. Las rutas de la app vieja (editor, proyectos, ediciones, shorts, media, pagos, MIX, trabajos y el admin viejo `/api/admin/{resumen,usuarios,costes}`) dan 410 con `{"codigo","texto"}` antes de auth y de Aurora (`server/app_vieja.py`); `/automatiza` deja de servirse (`pipeline/publico.py`); los workers descartan sus trabajos. **Créditos, Imagen y Copiadora (OS·45):** `creditos=False` en `DEV` pone `CREDITOS=apagados` y `CREDITOS_BACKEND=off`; `/api/creditos`, `/api/imagenes`, `/api/estilos`, `/api/moderar`, `/api/estilo`, `/api/competencia`, `/api/clip` y las páginas de Imagen dan 410 `creditos_apagados`, y el worker descarta los trabajos `imagen`, `estilo_analizar`, `competencia` y `clip`. Prod sigue igual |
| **Infraestructura**: `aws-media-api-dev` y `aws-media-jobs-dev` reciben el clúster del stack de la base | Soltarlos en el CDK y desplegar antes de borrar `aws-media-db-dev`: CloudFormation no borra un stack que otro usa. **Hecho en código (OS·77):** en dev reciben los dos ARN como texto (`infra/stacks/aurora.py`), leídos al sintetizar de los outputs de la base; la base conserva sus dos exports para que el `deploy --all` no se trabe. Prod sigue igual. **OS·81 en dev (E3b):** `aurora=False` en `DEV`: `app_dev.py` ya no declara `aws-media-db-dev` y el API, los jobs y el invitador no reciben la base (sin `DB_*`, sin `STATE_BACKEND=postgres`, sin permiso de Data API). Orden: deploy de dev → `--verificar` → `aws cloudformation delete-stack --stack-name aws-media-db-dev` |

Dev es el ensayo de M6: se apaga primero ahí.

### Lo que se creó con Imagen (D-M3)

Imagen se apaga junto con los créditos. Lo que los miembros crearon **ya vive en S3**, en el
bucket de media, separado por miembro (el `sub` de Cognito) y con su identificador:

| Qué | Dónde |
|---|---|
| Imágenes creadas y editadas | `imagenes/<sub>/<12 hex>.jpg` |
| Clips de video | `usuarios/<sub>/clips/<id>.mp4`, con su `<id>.json` |
| Pedidos en segundo plano | `usuarios/<sub>/imagenes-pedidos/<id>.json` |

El bucket tiene `RETAIN` y versionado (`infra/stacks/media.py`): apagar Imagen o borrar su
stack no borra los archivos, y un borrado por error se puede deshacer. Lo que une el `sub`
con la persona (su correo) está en Cognito, en `miembros` (DynamoDB) y en la tabla `usuarios`,
que va a S3 en la exportación de M6.

**El inventario (OS·74):** `tools/indice_imagen.py --entorno dev` cuenta (ensayo) y con
`--ejecutar` escribe `indices/imagen/<fecha>.json` y `.csv` en el bucket de media: sub,
correo, tipo (`imagen`, `clip`, `clip_datos`, `pedido`, `estilo`), clave, fecha y bytes. Los
perfiles de la Copiadora (`usuarios/<sub>/estilos/`) también entran. El correo sale de
Cognito y, si la cuenta ya no está, de la fila del miembro. `indices/` está cerrado al CDN
y nada se pisa (`IfNoneMatch`). Con prod solo lee (regla del 9 dic: solo dev).

### Los costos de IA sin Aurora (D-M4)

**Hoy hay tres fuentes que escriben en la tabla `costes` de Aurora:**

1. **Langfuse**, la fuente de verdad de lo que cuesta cada llamada de IA, con su
   usuario. Una corrida diaria (`tools/costes.py`, EventBridge en el stack de jobs) lo
   copia a `costes`.
2. **La estimación de cómputo** por corrida (`pipeline/costes_infra.py`): solo la
   escriben los workers de la app de edición.
3. **Lo externo de la app de edición**: Apify, clips y análisis de estilo o de
   competencia.

**El panel** (`server/admin_api.py`) suma esa tabla.

**Cómo se separa:**

1. **Contador en DynamoDB** (`pipeline/dynamo/costos.py`; hecho el 7 dic 2026 y
   conectado a COI). En `sistema`, una fila por mes, herramienta y miembro:
   `pk = COSTO#2026-12`, `sk = coi#<sub>`, con `usd`, `llamadas` y `sin_precio`.
   Desde el 7 dic 2026 la misma escritura suma también en el día (`d07_usd`,
   `d07_llamadas`, `d07_sin_precio`, día en UTC) y deja `ultima` (la hora de la última
   llamada), para la gráfica día a día del panel. Lo anotado antes no trae días: va al
   total y a `sin_dia`, nunca a un día inventado. El panel filtra por herramienta al leer
   (`del_mes(mes, "coi")`: la misma consulta del mes, filtrada por el prefijo de `sk`).
   - Cada llamada le SUMA con `ADD`, de forma atómica: no se lee antes de escribir y dos
     llamadas a la vez no se pisan.
   - El total por herramienta se suma al leer: cada llamada es UNA escritura.
   - El mes es el de UTC, como factura el proveedor.
   - El costo se calcula en el momento con la tarifa de `tools/pricing.json`. Si no hay
     precio, la llamada cuenta en `sin_precio` y no suma dólares inventados.
   - COI anota toda llamada al modelo que respondió, también las que no gastaron un uso,
     porque el proveedor las cobra igual. Las que no respondieron no se anotan.
   - Anotar nunca tumba la respuesta y espera a lo más 1 s.
   - Solo números: nada de lo que la persona escribió.
   - Anota con `OS_BACKEND=dynamo` (dev desde M4, prod desde M5).
   - Para verlo, mientras llega el panel nuevo:
     `venv/Scripts/python tools/costos_os.py --entorno dev` (solo lee; `--mes 2026-12`,
     `--todos`).
   - La copia de Aurora (`tools/aurora_a_dynamo.py`) no toca estas filas y, si las ve,
     sabe que el cambio ya se hizo.
2. **Langfuse sigue igual**, para el detalle por persona y por llamada; el contador
   es el resumen que lee el panel (unas pocas filas al mes).
3. **La corrida diaria** Langfuse → `costes` solo existe en prod (dev no tiene claves de
   Langfuse): se apaga con la Aurora de prod. En dev los costos no frenan nada.
4. **Las fuentes 2 y 3** se van con la app de edición: no se migran.
5. **La tabla `costes`** va a S3 en la exportación de M6.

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
| D-M1 | ¿La publicidad se queda sin la app de edición? | **Decidido (6 dic 2026): se apaga, no se borra**, junto con toda la lógica de Blotato (conectar la clave, publicar, agenda y MIX), para no tener conflictos. Cuando vuelva, las dos versiones están en la sección 7 |
| D-M2 | ¿El Asistente público de `/automatiza` vuelve a abrirse? | **Decidido (6 dic 2026):** no. Sus tablas van a S3; el plazo de borrado se decide después |
| D-M3 | ¿Imagen se queda en el OS? Hoy cobra créditos, que se apagan | **Decidido (7 dic 2026): se apaga junto con los créditos.** Antes, todo lo creado queda en S3 con su miembro y su identificador, para que ese trabajo no se pierda |
| D-M4 | ¿Quieres seguir viendo cuánto gasta cada herramienta de IA? | **Decidido (6 dic 2026):** sí, para ver qué tan sostenible es. Langfuse ya traza cada llamada con el usuario; un contador por mes y herramienta en `os-sistema` lo deja a la vista del panel. El libro viejo (`costes`) va a S3 |

**De Claude, mientras tanto:** M1 y M2 se pueden escribir sin el inventario.
M3 necesita el inventario y las decisiones, para saber qué copiar.

---

## 6. APIs externas que siguen después de la migración

Revisado en el código el 6 dic 2026. Precios solo de `tools/pricing.json`.

| Servicio | Para qué | Herramienta del OS | Precio | Quién paga |
|---|---|---|---|---|
| OpenAI `gpt-5-mini` | Responder, moderar preguntas, escribir textos | COI, «Pregúntale a la clase» (moderación) y la publicidad con IA | $0.25 dólares por millón de tokens de entrada, $0.025 en caché, $2.00 de salida | Nosotros |
| fal → Grok Imagine (`xai/grok-imagine-image`) | Crear y editar imágenes | Imagen y la publicidad con IA | $0.02 dólares por imagen, más $0.002 por imagen de referencia | Nosotros |
| Anthropic Claude (Sonnet 5.5 / Opus 5.5) | Armar la temporada (`HANDOFF-RAG.md` R6) | Roadmap y temporadas | Sonnet: $2 / $10 dólares por millón (entrada / salida); Opus: $4 / $20 | Nosotros |
| Pinecone | Buscar en las clases del Aula; los vectores los hace Pinecone mismo (índice `aula-v1` con embedding integrado, D2 del handoff) | «Pregúntale a la clase» y temporadas | Sin precio confirmado: verifica tu crédito en el dashboard | Nosotros |
| AssemblyAI `universal-3-5-pro` | Transcribir las clases del Aula, una vez por clase | Ingesta del RAG | $0.21 dólares por hora | Nosotros |
| Langfuse | Trazas y costo de cada llamada a IA (D-M4) | Observabilidad | No está en `pricing.json` | Nosotros |
| Blotato | Publicar y programar en redes. **Apagado por ahora** (D-M1) | Publicidad y agenda | Plan Starter: $29 dólares al mes | **El miembro**, con su propia clave |
| AWS Cognito + SES | Códigos para entrar y correos de invitación | Login e invitador | No está en `pricing.json` | Nosotros |

Dejan de usarse, porque sus herramientas no pasan al OS: los modelos de video de
fal (Veo y otros), ElevenLabs (audio y música) y Apify (Competencia). Los
embeddings de `/automatiza` (Gemini, Titan y OpenAI) también, porque queda cerrado.

---

## 7. La publicidad sin la app de edición (D-M1, apagada por ahora)

**Versión 1 · «Programar publicaciones», sin IA.** El miembro sube su imagen o
video, escribe el texto y elige día y hora. La API se lo pasa a Blotato con
`scheduledTime` (`pipeline/blotato.py` ya lo hace) y **Blotato publica a esa
hora**: no hace falta CloudWatch ni EventBridge. La pantalla que lista lo
programado, cambia la hora y cancela ya existe (`docs/migracion/agenda.md`) y no
cobra. Falta una pantalla sencilla de «subir y programar» que no dependa de un
proyecto de video. Para nosotros cuesta casi nada: dos llamadas a la Lambda y una
fila en DynamoDB por publicación. El miembro paga su plan de Blotato.
Por verificar: si el navegador puede subir directo a Blotato (su subida
prefirmada) o si la subida pasa por S3 y la Lambda.

**Versión 2 · Con una imagen de IA al día (como MIX hoy).** Cada día Grok parte
de la foto del producto y `gpt-5-mini` escribe el texto. Imagen: $0.02 + $0.002
dólares de referencia = $0.022. Texto, con tokens supuestos (2,000 de entrada y
800 de salida): unos $0.002 dólares. **Unos $0.024 dólares por publicación, unos
$0.72 dólares por miembro al mes si publica diario**; con 100 miembros, unos $72
dólares al mes. Sin créditos, necesita un tope por persona. Usa el despachador
que ya corre cada hora.

---

## 8. Altas automáticas: Skool → StickyHive → API → DynamoDB (antes Zapier)

**Cambio (16 dic 2026): Zapier sale del todo.** Palabras del dueño: «quitaremos zapier y
vamos a dejar a sticky hive». Las altas y las bajas llegan por StickyHive, con «Send Custom
Webhook», a `POST /api/skool/eventos` (`server/skool_eventos_api.py`), con un secreto por
entorno en SSM. El alta (`member_joined`) crea o completa la fila de `miembros`: lo del CSV
gana, entra sin plan (lo llena la siguiente carga) y **no crea la cuenta en Cognito**: la
invitación sale con el bot cuando la carga del CSV trae el plan (`/acceso` no sirve sin cuenta).
Las bajas solo se
anotan; suspender es a mano desde el panel (el dueño aprobó el plan así el 16 dic; el aviso
de privacidad dice «revisamos a mano»). Configuración y orden de pasos:
`docs/os-v4/HANDOFF-ADMIN.md` §9. Lo de abajo queda como historia del diseño con Zapier.

Hoy las altas van por el **export CSV** de Skool: el dueño lo baja, lo carga con
`tools/invitaciones.py cargar` y el bot diario (`worker/invitador.py`) crea la
cuenta en Cognito, que manda la invitación. El plan original (M9 en
`PLAN-PRODUCTO.md`) era por Zapier y se cambió por el CSV el 22 oct 2026. Con
la migración se retoma Zapier, con DynamoDB en medio.

**Estado (7 dic 2026): en pausa, a propósito.** El Zap de prueba funciona (abajo), pero
de momento NO se conecta al sistema: la invitación oficial se hace en **prod** y las
altas pasan solo ahí. Dev no recibe altas de Skool, así que la conexión no bloquea
apagar la Aurora de dev. Cuando se retome, este es el diseño:

```
Skool (nuevo miembro de pago)
  └─► Zapier (disparador de Skool + Webhooks: POST con un secreto)
        └─► API: POST /api/altas  (Lambda)
              ├─ 1. Guarda o actualiza la fila en os-miembros (por correo)
              ├─ 2. Anota el evento en os-actividad
              └─ 3. Crea la cuenta en Cognito → Cognito manda la invitación
                    (con SES cuando esté en producción, ver abajo)
Bot diario (el de hoy, sobre DynamoDB) → recordatorios R1 a R3
Export CSV (cada 3 días) → detecta bajas y altas que Zapier no avisó
```

**Por qué DynamoDB va en medio y Zapier no habla directo con Cognito:**

- **Zapier reintenta** cuando algo falla, así que la misma alta puede llegar dos o
  tres veces. La fila por correo con escritura condicionada hace que la segunda
  no cree otra cuenta ni mande otra invitación.
- **Una sola fuente de verdad**: Zapier y el CSV escriben la misma fila; el bot de
  recordatorios, el panel de administrador y el login leen de ahí.
- **El secreto y las reglas viven en nuestro código**: el tope de correos del día,
  los sospechosos (`revisar`), los excluidos y la página `/acceso`.

**Reglas del endpoint:**

- Secreto compartido en el encabezado: sin él, quien descubra la URL se da de alta solo.
- Idempotente por correo (en minúsculas y sin espacios).
- Si el tope del día ya se usó, la fila queda guardada y la invitación sale con el bot.
  Es necesaria: hubo picos de 16, 21 y 33 pagados en un día (28 nov, 30 nov y 1 dic).
- El endpoint no suspende a nadie: las bajas salen del CSV (siguiente apartado).

**Las bajas (decisión del dueño, 3 dic 2026): se suspenden solas.** Antes decía «las
revisa el dueño»; eso cambió.

- **Propuesta, sin confirmar:** suspender solo si la persona falta en **dos exports
  seguidos**, para que un export mal descargado no suspenda a nadie. Es además de la
  protección que ya tiene `cargar` contra exports recortados.
- Suspender no borra: los datos se quedan. El aviso de privacidad dice que la cuenta
  se cancela a los 90 días de suspendida.
- **Prerrequisito legal:** el aviso de privacidad publicado (`static/privacidad.html`,
  sección de bajas) dice «revisamos a mano… No es un proceso automático». Esa frase
  cambia ANTES de encender la suspensión automática. La redacción es del dueño
  (responsable: Fundamentos AI LLC).

**Lo verificado del disparador (7 dic 2026).** Plugin de Zapier activo en el grupo de
Skool desde el 3 dic, y un Zap de prueba publicado ese día: Skool «New Paid Member» →
una hoja de Google Sheets del dueño.

- Los 6 pagados posteriores a la publicación llegaron a la hoja, ninguno de más.
- Tardan de 14 s a 2 min: Zapier revisa cada 2 minutos.
- **Campos:** `id` (32 hex), `created_at` (UTC con nanosegundos), `first_name`,
  `last_name`, `email`. **Nada más:** sin plan, precio, intervalo, tier ni estado.
- Devuelve el historial completo (311 registros al 7 dic, desde el 13 ago); Zapier
  dispara solo con los ids nuevos.
- Un registro por persona: **no avisa de renovaciones ni de bajas**, y los de $0
  (FAI e importados) no salen; esos siguen llegando solo por el CSV.
- **Sin verificar:** si `id` es el id de usuario de Skool o el de una transacción. Si
  es el de usuario, une el correo con el perfil de Skool. Hasta saberlo, la llave
  sigue siendo el correo (§2).
- La hoja de prueba tiene correos de miembros: se borra cuando el Zap pase a Webhooks
  o a S3.

**Prerrequisito: el correo.** Desde el 7 oct 2026 el pool firma como
`hola@irremplazables.xyz`, pero el envío sigue siendo el **integrado de
Cognito** (`COGNITO_DEFAULT`, ver «El remitente de los correos» en
`docs/OPERACION.md`): **tope de 50 correos al día por cuenta**, compartido por
prod y dev. Según `PLAN-PRODUCTO.md` (M26), SES sigue en **sandbox**, y en
sandbox cambiar Cognito a SES es peor: solo entrega a direcciones verificadas.

**El opt-in no quita el tope.** Que la gente haya dado su correo al pagar en
Skool no cambia nada técnico: los 50 al día son del correo integrado de
Cognito y aplican igual con o sin opt-in. Lo que sí hace el opt-in es
**justificar el ticket**: invitaciones transaccionales a una lista cerrada de
miembros que pagaron y dieron su correo, sin marketing. El tope se quita con
dos cosas: el acceso de producción de SES (lo abre el dueño, una vez para toda
la cuenta) y pasar el pool a `UserPoolEmail.with_ses(...)`. Mientras tanto, el
endpoint guarda la fila y la invitación sale con el bot dentro del tope.

Antes del ticket va el DNS (tarjeta OS·35 en Trello): en .xyz ya están la
identidad del dominio y DKIM; faltan el MAIL FROM `mail.irremplazables.xyz`
(MX + SPF en `mail`) y DMARC. Tres dominios no suben el tope: la cuota de SES
es de la cuenta y el pool firma con una sola dirección.

**Del dueño (al retomar):**

1. Confirmar si SES ya salió de sandbox (depende del DNS, OS·35).
2. ~~Qué campos manda el disparador~~: respondido arriba (7 dic 2026).
3. Cómo llega Zapier a AWS. Las dos opciones son apps Premium de Zapier; confirmar
   en Zapier › Settings › Billing & usage si el plan es de pago o prueba.
   - **Webhooks → `POST /api/altas`**: el diseño de arriba.
   - **«Create Text Object» en S3**: un JSON por alta, sin endpoint público, que
     procesa el bot.

   Ojo: aunque se elija S3, los miembros no viven ahí. Viven en `os-miembros`
   (DynamoDB) y Cognito; S3 solo recibe el archivo de entrada.
4. Qué plan ve un pagado nuevo mientras llega el CSV, que es el único que trae precio
   e intervalo. Con los créditos apagados, el plan solo decide si ve los beneficios
   anuales. Opciones:
   - «pendiente» hasta el CSV (≤ 3 días);
   - mensual por defecto, y el CSV lo sube a anual.

   En pantalla se ven igual si «pendiente» se muestra como mensual.
5. Confirmar la regla de suspender tras dos exports seguidos, y cambiar el aviso de
   privacidad antes de encenderla.

**Operación y seguridad:**

- «Generar nueva clave API» en el plugin de Skool invalida la que usa Zapier: no
  rotarla sin reconectar.
- Las claves (Skool, IAM o el secreto del webhook) las pega el dueño en Zapier; nunca
  van en el chat ni en el repo.
- Un agente que importe `pipeline/` desde otra carpeta hereda el `.env` de prod: fijar
  los ARNs de dev y no hacer POST.
