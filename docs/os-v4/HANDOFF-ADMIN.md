# HANDOFF — Pantalla de administrador del OS (Irremplazables OS v4)

**Fecha:** 2026-12-07 · **Estado:** el admin de hoy funciona sobre Aurora y se va con ella. Del admin
nuevo ya están R1, R2 y R3 en solo lectura (back, pruebas y pantalla `#/admin` del OS, ver 1.8); lo demás
de la Fase 3 está diseñado y no tiene código. · **Para:** el dueño (secciones 0 y 4) y la sesión de IA
que lo construya (todo): el admin y el rol coach los construye el dueño con esa sesión. · **Origen:** la migración a DynamoDB (`MIGRACION-DYNAMO.md`) y la Fase 3 de
`FASES.md`.

Marcas: **[V]** = lo verifiqué en el repo el 7 dic 2026. **[DUEÑO]** = lo decide el dueño; no se
construye por suposición.

Antes de tocar nada, lee también: `CLAUDE.md` (reglas duras del repo), `docs/os-v4/FASES.md`,
`docs/os-v4/ADMIN-V6.md` y `docs/os-v4/MIGRACION-DYNAMO.md`.

---

## 0. Resumen en una pantalla (para el dueño)

**El OS reemplaza al Estudio** (decisión del dueño, 7 dic 2026): `os/` es la app que se queda y
`web/estudio/` se va. Por eso el admin nuevo vive en el OS y en el Estudio no se construye nada nuevo.

**Hay dos administradores:**

1. **El de hoy**, en `/estudio/admin/`. Tiene 4 pestañas: Ingresos, Costos, Flujo y Clases. Las tres
   primeras leen créditos, costos y películas de Aurora, así que **se van con Aurora**. Clases se queda:
   su back ya funciona sobre DynamoDB; su pantalla se muda al OS antes de que se apague el Estudio.
2. **El nuevo** (Fase 3), diseñado en el lienzo v6: Pulso, Activación, Miembros, Mensajes, Contenido,
   Beneficios y sesiones, y el rol coach (D-H4). **Casi todo depende del avance de los miembros** (pasos,
   ficha, medallas), que todavía no tiene back: hoy vive en el navegador con datos de muestra.

**Lo que ya se puede construir con datos reales,** sin esperar al back de miembros:

- **Costos de IA del mes**, por herramienta y por miembro. El contador ya existe en DynamoDB (D-M4).
- **Miembros del export de Skool**: plan, categoría, precio, fecha de ingreso, estado
  (ok / revisar / excluido) y si ya tiene cuenta en el OS.
- **El invitador**: invitaciones y recordatorios enviados, el interruptor (modo, tope, cada cuántos
  días), las cargas del CSV y el cupo del día. Hoy se maneja solo por consola.
- **Clases**: el back ya está; falta mudar su pantalla al OS (R6).

**Lo que el dueño dijo (7 dic 2026):** saldos y usuarios van a S3 con la exportación de Aurora. Cómo se
junta la sesión del panel lo define el dueño después. Esta sesión **no migra** las vistas de Ingresos,
Costos (la vieja) ni Flujo.

**Decisiones:** sección 4. Decididas: D-H1 (en el OS), D-H3 (el invitador es un monitor) y D-H5 (al abrir
el panel). Pendientes del dueño: D-H4 (qué ve el coach), D-H6 (cómo se publica el OS), D-H7 (si el API
puede leer la lista de cuentas de Cognito) y D-A1 a D-A3.

**Avance (7 dic 2026):** R1 (costos de IA), R2 (miembros del export) y R3 (el invitador) ya existen en solo
lectura: tres GET bajo `/api/admin/panel/` y la pantalla `#/admin` del OS (1.8). Se ven con datos reales
cuando el OS se publique junto al API (D-H6) en un entorno con `OS_BACKEND=dynamo`; mientras, sin API detrás
la pantalla enseña datos de muestra (sin aviso, por decisión del dueño). Lo que haría el bot hoy sigue siendo
de consola (D-H7). El mismo día, a pedido del dueño: secciones en barra lateral, cifras de costos que se eligen
para verlas día a día en una gráfica, y el costo por miembro ordenado por uso reciente (1.8). Después, un
selector de herramienta junto al mes (Todas, COI…) que filtra toda la vista de costos.

**Avance (9 dic 2026):** el OS ya se sirve en `/os/` de dev (OS·48) y R1 se vio con datos reales (OS·67
cerrada). **R6 hecho en código** (OS·69, rama `claude/youthful-wright-esyzwj`): la sección **Grabaciones** del
panel es hoy la pantalla de Clases del Estudio, mudada al OS sobre `/api/admin/clases` sin cambiar el back
(crear, editar, subir el video a S3, confirmar, medir, vista previa, archivar y restaurar). Lógica en
`os/src/lib/admin/clases.ts` (con pruebas), pantalla en `os/src/screens/admin/`. Se queda montada al cambiar
de sección para no perder una subida. Grabaciones (OS·69.1) llega encima de esta lista cuando «Fase 1 y RAG»
fije el contrato (`docs/AULA-GRABACIONES.md`, «Contrato v1»).

**OS·69.1 Grabaciones, UI hecha sobre el contrato v1 (9 dic 2026, misma rama):** la sección agrupa las
lecciones familia → curso → lección.
- **Subir grabación:** familia, curso, título, lugar (al final, si no lo cambias) y el video. Se crea la
  lección y el video se sube solo.
- **Procesar…:** primero el ensayo con el costo de `pricing.json` por partida («sin precio confirmado» para
  Pinecone y StickyHive) y luego la confirmación con el monto. Igual para «Reintentar…».
- Cada lección muestra los pasos del flujo, el resumen y la liga de Loom (de solo lectura) y el post por
  aprobar, que se puede editar u omitir.
- **Sustituir video**, **Retirar…** (con el título exacto) y el historial.
- «Ver retiradas» lista las lecciones retiradas y archivadas, con Restaurar.
- Las clases sueltas de R6 quedan abajo, en «Clases sueltas».
- La lista se vuelve a pedir cada 20 s mientras algo se procesa.
- Lógica en `os/src/lib/admin/grabaciones.ts` (con pruebas); pantalla en
  `os/src/screens/admin/{Grabaciones,TarjetaLeccion,FormularioLeccion}.tsx`.
- Sin datos reales hasta G2 (el catálogo pasa a la tabla) y sin procesar de verdad hasta G3 (el worker; antes
  el back contesta 503 `procesar_apagado`).
- Lista para las 109 importadas de G2 (PR #221): son de origen «liga», ya están en línea y no se procesan.
  La liga de relleno «POR-LLENAR» no se vuelve enlace; se marca «Falta la liga de Skool» y se pega con
  **Editar** (título, lugar y liga). Cada curso dice cuántas faltan. El historial muestra «Se importó del
  catálogo».
  Si la lección ya tenía Loom, G2 guarda en `liga` la URL de Loom: el panel tampoco la toma como de Skool.
- **Curso nuevo** (entrega E1): en «Subir grabación», «+ Curso nuevo…» agrega el curso a la familia elegida
  con `POST /api/admin/clases/familias {familia, curso}` (ruta de «Fase 1 y RAG») y luego da de alta la
  lección en el lugar 1. Si ya existe en esa familia se usa ese; si está en otra, no se puede. Si el servidor
  todavía no tiene la ruta (404/405), lo dice en palabras. «+ Familia nueva…» crea la familia (al final) con
  ese curso. La carpeta de Loom se crea al procesar la primera lección. El historial distingue el costo
  estimado (`procesar`) del real (`procesada`).
- La liga de Skool automática (paso `skool` con StickyHive) queda para G4, en la entrega E4.
- **E2 (worker de G3, PR #224):** el ensayo nombra cada costo como su paso («Subir a Loom») y un monto 0 dice
  «sin costo»; un reintento no promete el flujo entero. El historial suma `procesada` / `retirada` (costo
  real) y `fallo` (con su paso), con el admin que mandó la operación (`por`). Al pasar el cursor por un
  paso sale cuánto tardó («3 min») o cuánto lleva, de `inicio`/`fin`. El post en `error` dice el texto fijo de `publicar_post` y que
  todavía no se reintenta desde aquí; publicado sin `liga`, dice cuándo salió. Una retirada dice si el retiro
  sigue, en qué paso falló (sin reintento: a mano), si Loom no la movió a «Retiradas» (`mover_pendiente`) y,
  al restaurar, que su video de Loom sigue privado.
- **E2 cerrada el 9 dic 2026** (deploy dev `dev-8a0db85…`, probada por el dueño con la lección 17). Después, a
  pedido del dueño: el post por aprobar se edita en tres partes, título (primera línea, hasta 200), texto y
  la liga del video (solo se ve; se puede quitar). Al aprobar se unen con una línea en blanco, como espera
  `partir()` del worker: la API no cambia. Pendiente de Fase 1, en E3 después de OS·45 (G4): crear la lección
  en el Aula de Skool (hoy solo sale el post) y medir la duración de videos grandes.
- **E3 · G4 en el panel** (contrato de Fase 1 en `claude/festive-fermat-xdpfl3`, sha 0b6b4e5):
  - pasos `subir_aula` («Subir al Aula de Skool») y `retirar_aula` («Despublicar del Aula»), con su ícono;
  - «Ver en Skool» sale de `aula.url`, salvo que la página esté despublicada;
  - la tarjeta avisa si la página sigue en borrador, y en una subida en línea sin `aula` (de antes de G4)
    dice que se agregue a mano;
  - al retirar, si `retirar_aula` salió omitido, avisa que se despublique a mano; al restaurar, que en el
    Aula sigue despublicada;
  - «Subir» muestra «Carpeta en el Aula de Skool» solo en los cursos de `secciones_aula` (hoy Vende 24/7);
    vacía = la raíz, manda `seccion` y `seccion_invalida` va a ese campo;
  - `curso_sin_aula` (409 al procesar) sale con el texto del servidor, como los demás errores.
- **E4 · Comunicación, primera parte** (10 dic 2026, lo pidió el dueño). Es SOLO LECTURA de StickyHive y tiene
  dos cuadros:
  - **Mensajes directos a miembros:** las secuencias de StickyHive. Muestra cómo entra y sale un miembro,
    los pasos (esperas, mensajes, correos, etiquetas, condiciones con sus ramas) y cuántos inscritos hay.
  - **Automatizaciones:** los workflows agrupados por los disparadores que eligió el dueño, en este orden:
    - entra, se activa, se vuelve inactivo, regresa;
    - va a cancelar, le rechazan la tarjeta;
    - publica su primer post, nadie contestó su primer post.

    Para cada uno se ve qué hace, cuándo corrió por última vez y cuántas veces corrió.

  Cómo está armado:
  - Rutas: `GET /api/admin/panel/comunicacion/{mensajes|automatizaciones}[/{uid}]`, en `panel_admin_api.py`,
    detrás de la misma puerta del panel.
  - La traducción vive en `pipeline/comunicacion.py`. Usa el `ClienteMCP` del post de Grabaciones con
    `STICKYHIVE_API_KEY`, que el API ya carga de SSM, así que no cambia nada de infraestructura.
  - El HTML de un correo llega como texto y cada imagen en base64 queda como «[imagen]». Una sola
    automatización pesaba 2.4 MB.
  - No salen `reply_to` ni `sender_user_id`.
  - El log solo guarda la clase del error.
  - Todavía no se puede prender, apagar ni editar nada desde el panel: el dueño lo ampliará después.
  - Antes de mandar mensajes automáticos desde el OS hay que cambiar el aviso de privacidad.
- **OS como principal** (11 dic 2026, lo pidió el dueño mientras OS·48 y OS·72 esperan prod). Va con
  la bandera `os_principal` de `infra/entornos.py`: dev la tiene en True y prod en False. Con ella,
  el CDK pone `OS_PRINCIPAL=1` en la Lambda del API, y `server/os_web.py` hace esto:
  - «/» sirve el OS y `/assets/*` sus archivos. La portada del Estudio deja de salir en «/».
  - `/os/` lleva a «/». El navegador conserva el `#/ruta`, así que el panel queda en `/#/admin`.
  - `/estudio/` lleva a «/». El login aterriza ahí, así que quien entra cae en el OS.
  - Las pantallas de adentro del Estudio no cambian. D-H1 ya decidió que el OS reemplaza al Estudio;
    lo que sigue abierto es cuándo se apagan esas pantallas viejas.
  - Hace falta deploy de `aws-media-api-dev` con la imagen nueva, porque cambia el CDK.
- **«Pregúntale a la clase» en el OS** (12 dic 2026, tarea 4 del RAG; es el front de R4). Es una
  pantalla del miembro, no del panel: `#/herramientas/pregunta`, y la abre «Abrir» en Herramientas
  (`abre` en `HERR`).
  - **Archivos:** `os/src/screens/Pregunta.tsx` (la pantalla) y `os/src/lib/pregunta.ts` (el cliente
    y la lógica, con pruebas en `pregunta.test.ts`).
  - **Llamadas:** `GET /api/os/pregunta/estado` (cuántas le quedan y si está encendida) y
    `POST /api/os/pregunta`, las dos con la cookie `token`. El contrato es el de `pipeline/aula_pregunta.py`.
  - **Lo que enseña la respuesta:**
    - la mejor clase con su minuto («Míralo desde el 12:40»), el fragmento tal cual se dijo y
      «Ver la clase»;
    - «Antes de la lección N conviene ver…», si aplica;
    - la ruta agrupada por curso en el orden del Aula, con sus tramos;
    - `otras`, solo si la ruta no trae nada más.
  - **Cobertura:** con «parcial» lo dice («Lo más cercano que encontramos»). Con «ninguna» no presenta
    ninguna lección y aclara que no cuenta para el tope.
  - **Ligas:** una de relleno (`POR-LLENAR`) o que no es http(s) no se vuelve enlace.
  - **Estados:**
    - 401: «Entra con tu cuenta» → `/entrar?volver=/os/#/herramientas/pregunta`. `/entrar` no acepta «/»; `/os/` lleva al OS en los dos modos.
    - Apagada (`encendida: false` o `no_disponible`): «Todavía no está lista».
    - Tope: la cuenta del día lo dice y el botón se apaga.
    - `rechazado`: el texto del servidor.
    - `texto_invalido`: el aviso va bajo el campo.
  - **Muestra:** sale solo sin API detrás (Vite solo), como en el panel, con lecciones reales y
    minutos de relleno, y la pantalla lo dice.
  - **Falta:** «También vive en cada paso de tu roadmap» espera a R6. El texto de la pregunta viaja
    a Pinecone y a la moderación, y eso tiene que ir en el aviso de privacidad antes de prod
    (HANDOFF-RAG §8).
- **Los caminos ya son los del Aula** (12 dic 2026, tarea 5 del RAG; lo decidió el dueño).
  - **Fuente:** `media/library/aula/caminos.json`: por camino, su `id`, `nombre`, los cursos del Aula
    que entran y el tema de cada una de las 4 semanas. Lo leen el OS y la temporada del RAG (R6, Fase 1).
  - **Copia:** el build de `os/` solo ve `os/`, así que el OS lee `os/src/data/caminos.json`, que es
    copia exacta. `tests/test_caminos.py` falla si las dos no son iguales byte a byte, si un curso no
    está en el catálogo o si Fundamentos no va primero. Al cambiar un camino, se cambian las dos.
  - **Mapeo:**

    | Camino | Cursos (en orden) |
    |---|---|
    | Empezar desde cero | Prompting, Flash Básico, Claude 101 |
    | IA en mi negocio | Prompting, Flash Básico, Claude Cowork, Claude Chrome, Vende 24/7 en WhatsApp |
    | Vender IA a clientes | Prompting, Flash Básico, Claude 101, Claude Chrome, Claude Cowork, Vende 24/7 en WhatsApp |
    | Crear audiencia con IA | Prompting, Flash Básico, Marketing y Creación de Contenido con IA, Blotato |

  - **En pantalla:** `CAMINOS` (`os/src/data/contenido.ts`) toma de ahí el nombre, los cursos y las
    semanas. Lo demás (perfil, para quién, la entrega) sigue escrito en `contenido.ts`. Los pasos de
    cada semana siguen siendo de muestra hasta R6.
  - **El estado guarda el `id` del camino** (13 dic 2026), no su lugar en la lista: reordenar
    `caminos.json` ya no le cambia el camino a nadie. `caminoDe(id)` lo busca (un id que ya no existe
    cae en el primero) e `idCamino()` traduce el número que guardaba el navegador hasta el 12 dic, con
    el orden de entonces fijo en el código. OS·44 (Fase 1) debe guardar ese mismo `id` en el back.
- **Sin temporada por ahora** (13 dic 2026, lo dijo el dueño): solo «recuperación por cursos»; después se
  verá si se mejora. Para probarla: `python tools/prueba_caminos.py [--camino <id>] [--corte 0.3]`. Busca el
  tema de cada semana SOLO en los cursos del camino y enseña las lecciones en el orden del Aula. No escribe
  nada; son 13 búsquedas en Pinecone, que va en la capa gratuita.
  - Primera corrida (13 dic, rerank 8, corte 0.3): «Empezar desde cero» salió completo. En los otros tres
    la semana 1 no traía Fundamentos, y tres temas abstractos salieron casi vacíos.
  - Lo que decidió el dueño ese día, **provisional** («recuperaremos información de usuarios reales y ahí
    mejoraremos el RAG»): en `caminos.json`, `fijas` pone la semana 1 de mi-negocio, vender-ia y
    audiencia con 5 clases de Fundamentos, sin búsqueda: Prompting 2 y 3, y Flash Básico 2, 4 y 5.
    `busqueda` da el texto que se busca en la semana 4 de esos tres; el tema sigue siendo lo que ve la
    persona. El rerank se queda en 8 trozos.
- **Planes del dueño en `tools/pricing.json`** (13 dic 2026, OS·36): sección `planes_del_dueno`.
  Pinecone va en la capa gratuita; StickyHive y Zapier, con suscripción. Ninguno cobra por uso
  (`usd_por_uso: 0`) y no hay montos de suscripción. Nadie la lee todavía: el costo de Grabaciones
  (`pipeline/grabaciones.py`, `SIN_PRECIO`) y el de «Pregúntale» (`server/os_pregunta_api.py`) son de
  Fase 1. Cuando los conecten, esas partidas dejan de decir «sin precio confirmado» y el front de
  Grabaciones tiene que mostrar el plan.

**Altas y bajas de Skool (16 dic 2026, misma rama, «Va plan de bajas» y el «va» de las altas):** StickyHive avisa quién se fue, canceló o
regresó y la plataforma lo anota en la fila del miembro. Miembros trae la cifra y el filtro **«Bajas por
revisar»**, lo que avisó Skool en cada fila y los botones **Suspender…** y **Reactivar…** con confirmación.
Nadie se suspende solo. Las altas también llegan por StickyHive (Zapier sale): crean o completan la fila
del miembro. Cómo se configura StickyHive, el secreto y el orden para dev: **§9**.

---

## 1. Lo que YA existe (no reconstruir)

### 1.1 El admin de hoy: `/estudio/admin/` [V]

- **Front:** `web/src/pantallas/admin/` (React + Vite, sistema de diseño de `web/`). `Admin.tsx` arma las
  4 pestañas: `1 · Ingresos`, `2 · Costos`, `3 · Flujo` y `4 · Clases`. La lógica pura está en
  `logica.ts` y `logicaClases.ts`; las pruebas, en `Admin.test.tsx` y `Clases.test.tsx`. Entra por
  `web/estudio/admin/index.html`.
- **La versión vieja,** `static/admin.html`, tiene las mismas 3 primeras vistas. `docs/migracion/admin.md`
  explica la paridad entre las dos.
- **Back de las vistas 1 a 3:** `server/admin_api.py`.

| Ruta | Qué hace | De dónde lee |
|---|---|---|
| `GET /api/admin/resumen` | Margen por usuario: créditos cobrados, costo directo, tiempo de cómputo, bytes en S3, Aurora del mes | Aurora (`monedero`, `monedero_movimientos`, `costes`, `proyectos_gen`), S3 (`work/<sub>/`), CloudWatch |
| `GET /api/admin/usuarios/{uid}` | Detalle de un usuario: costo por corrida y trazas | Aurora (`costes`, `proyectos_gen`) |
| `POST /api/admin/costes/sync` | El botón «sincronizar ahora»: Langfuse → `costes` | Langfuse (solo prod tiene claves) |

**Todo eso se va con Aurora (M6).** Las tablas van a S3 en la exportación. No se migran.

### 1.2 Clases (pestaña 4): el back se queda, la pantalla se muda al OS [V]

- **Front de hoy:** la pestaña `4 · Clases` de `web/src/pantallas/admin/` (`logicaClases.ts`,
  `Clases.test.tsx`). Se rehace en el OS con sus componentes, sobre el mismo endpoint.

- **Back:** `server/clases_admin_api.py`, bajo `/api/admin/clases`. Crea, edita, sube el video directo a
  S3 con URL firmada, confirma, mide la duración con ffprobe, archiva y restaura.
- **Ya está migrado:** usa `db.clases_*`, que con `OS_BACKEND=dynamo` van a `pipeline/dynamo/clases.py`.
- **Sus reglas valen para todo endpoint nuevo de admin:**
  - El permiso va en el ROUTER (`dependencies=[Depends(_exigir_admin)]`), no ruta por ruta.
    `tests/test_clases_admin.py` recorre `app.routes` y exige 401 sin token y 403 sin el grupo.
  - Nada del navegador es una clave de S3, un precio ni una duración.
  - Nada se borra en S3: el rol de la Lambda no tiene `s3:DeleteObject`.
  - Ni URLs firmadas, ni ARNs, ni texto de nadie en los logs.
  - Los errores son `{"codigo", "texto"}`, con el texto listo para mostrarse.

### 1.3 El invitador: hoy solo por consola [V]

`tools/invitaciones.py` tiene las acciones `cargar` (el CSV de Skool), `aprobar`, `excluir`,
`historial`, `modo` (apagado / ensayo / activo, con `--tope` y `--cada`), `hoy` (lo que haría el bot) y
`estado`. El docstring del archivo explica cada una. Con `OS_BACKEND=dynamo` y `OS_TABLAS` trabaja
contra DynamoDB. **No hay pantalla de admin para esto** (decisión D-H3). Las altas de pago van a llegar
por Zapier en lugar de `cargar` (`MIGRACION-DYNAMO.md` §8, en pausa); el CSV se queda para las bajas.

### 1.4 El contador de costos de IA (D-M4): listo, sin pantalla [V]

- **Módulo:** `pipeline/dynamo/costos.py`. `del_mes("2026-12")` (o `del_mes("2026-12", "coi")`, solo
  esa herramienta) devuelve:

  ```text
  {"mes", "herramienta": None | "coi",
   "presentes": ["coi", …],                                   # herramientas con llamadas en el mes, sin filtrar
   "total": {usd, llamadas, sin_precio, miembros},
   "herramientas": {"coi": {usd, llamadas, sin_precio, miembros}, …},
   "por_miembro": [{herramienta, usuario (sub), usd, llamadas, sin_precio, ultima}, …],  # del que más gasta al que menos
   "dias": [{dia, usd, llamadas, sin_precio, miembros}, …],   # todos los días del mes, en UTC
   "sin_dia": {usd, llamadas, sin_precio}}                    # lo anotado antes del desglose por día
  ```

- **Por día (desde el 7 dic 2026):** `sumar` suma también en `dNN_usd`, `dNN_llamadas` y
  `dNN_sin_precio` de la misma fila, en la misma escritura atómica, y deja `ultima`. Total = suma de
  `dias` + `sin_dia`. Las filas de dev de antes (desde M4) no traen días: van a `sin_dia`.

- **Lo que cuenta:**
  - Hoy cuenta COI. Cada herramienta nueva que llame a un modelo debe llamar `costos.sumar(...)`.
    `server/coi_api.py` (`_anotar_costo`) es el ejemplo.
  - **`costos.CONOCIDAS`** (hoy `("coi", "biblioteca")`, en ese orden) son las herramientas del selector
    del panel, aunque el mes no tenga llamadas suyas. Las elige el dueño (8 dic 2026: COI y la Biblioteca
    de prompts; el resto lo dirá después). **La Biblioteca no llama a ningún modelo** (guardar o copiar
    un prompt no cuesta IA): sale en ceros, y una prueba vigila que su API no anote. Una herramienta que
    cueste IA llama a `sumar("<nombre>", …)` y se agrega ahí; si se olvida, igual sale en el selector en
    los meses en que anote.
  - El mes es el de UTC.
  - `sin_precio` > 0 significa que hubo llamadas sin tarifa en `tools/pricing.json`: el total en
    dólares se queda corto y la pantalla tiene que decirlo.
- **Consola de solo lectura:** `tools/costos_os.py --entorno dev`. Su función `correos()` traduce el sub
  al correo con el índice `por_sub`; reúsala.
- **Endpoint:** `GET /api/admin/panel/costos?mes=AAAA-MM&herramienta=coi` (R1, ver 1.8). La traducción de sub a correo
  ahora vive en `pipeline/dynamo/panel.py` (`correos_de`) y `tools/costos_os.py` la reúsa.

### 1.5 Quién es admin [V]

- **El grupo `admin` de Cognito.** `server/auth.py → es_admin()` lo lee del token. Un anónimo del camino
  público nunca es admin.
- **Cuidado en local:** sin Cognito (`auth.activo()` falso) **todos son admin**. No pruebes permisos a
  mano en local; pruébalos con el test que recorre las rutas.
- **Para hacer admin a alguien:** `venv\Scripts\python tools\usuarios.py admin <correo>`. Solo toca
  Cognito, no Aurora. La persona tiene que cerrar sesión y volver a entrar para que su token traiga el
  grupo.
- **El rol coach no existe todavía** (D-H4).

### 1.6 El diseño del admin nuevo [V]

- **`docs/os-v4/ADMIN-V6.md`:**
  - §1: qué se toma tal cual del lienzo v6.
  - §2: 10 ajustes de texto para que hable de nuestra app.
  - §3: 8 cosas que la app ya tiene y el admin no mide.
  - §4: lo que depende de algo que el miembro aún no tiene.
  - §5: las decisiones D-A1 a D-A3.
- **`docs/os-v4/FASES.md`, «Fase 3 · Administrador»:**
  - Las secciones 12, 13 y 14 del prototipo.
  - Las 7 reglas de mensajes:

    | Regla | Cuándo | Por dónde |
    |---|---|---|
    | R1 · Bienvenida | 24 h sin abrir el OS | correo |
    | R2 · Sin roadmap | 48 h | correo + aviso |
    | R3 · Sin primer paso | 72 h | correo + aviso |
    | R4 · Enfriándose | 7 días | Skool, manual |
    | R5 · En garantía sin actividad | menos de 14 días | Skool, manual |
    | R6 · Hito de cuatro pasos | al completar el paso 4 | aviso |
    | R7 · Temporada terminada | al terminar | correo |

  - Las notas del prototipo: Skool llega una vez al día; lo del OS, al momento; los mensajes en Skool
    los manda una persona.
- **El lienzo:** es un artifact de claude.ai (`ef53f158-4f53-4091-86ff-fde71cced5a4`, «Experiencia
  guiada v6»). **Pídeselo al dueño** si tu herramienta no lo puede abrir: `ADMIN-V6.md` lo resume, no lo
  reemplaza.

### 1.7 El front del miembro: `os/` [V]

- **Qué es:** React 19, Vite 8, TypeScript y Vitest. `npm run build` corre `tsc` y luego `vite build`.
- **Datos:** de muestra, guardados en `localStorage` (`os/src/state/store.tsx`). Sin back y sin deploy.
- **Lo que el admin querrá editar (D-A3) hoy está fijo en `os/src/data/contenido.ts`:** `PASOS` (lo que
  deja cada paso y sus minutos), `MEDALLAS` (umbrales; apagadas en pantalla desde el 24 dic 2026) y `EVENTO_URL`
  (las ligas de las sesiones).
- **La ficha** son 4 llaves en `os/src/lib/ficha.ts`.

### 1.8 El panel nuevo: R1 a R3, en solo lectura [V]

Hecho el 7 dic 2026, encima del PR #210 (necesita `pipeline/dynamo/`).

- **Back:** `server/panel_admin_api.py`, un router con prefijo `/api/admin/panel` y la puerta en el router
  (`no_admin` 403; `no_nube` 503 si `db.os_backend() != "dynamo"`; `no_disponible` 503 si DynamoDB falla;
  `mes_invalido` 422; `herramienta_invalida` 422 si el nombre no puede ser el de una herramienta: una
  que existe pero no anota da el mes en ceros, no error). Solo GET, `Cache-Control: no-store`, el log lleva la vista y la clase del error.
  - `GET /api/admin/panel/costos?mes=AAAA-MM&herramienta=coi`: `costos.del_mes()` (con `dias` y
    `sin_dia`) con correo y nombre de cada sub, más `por_persona`: cada miembro sumando sus herramientas,
    del que usó IA más recientemente al más viejo (los que no tienen `ultima`, al final por gasto), y
    `opciones`: las herramientas del selector (`CONOCIDAS` en su orden y después, en orden alfabético,
    las que tuvieron llamadas ese mes sin estar ahí). Con
    `herramienta`, todo (cifras, días, `sin_dia`, por miembro) es solo de ella; sin ella o vacía, todas.
  - `GET /api/admin/panel/miembros`: cada fila de `miembros` con si está en el export vigente, si tiene
    cuenta (`sub`), su último envío y cuántos salieron; más un resumen (en el export, sin cuenta, nunca
    invitados, por revisar, excluidos). **El plan (mensual, anual, FAI) y el precio salen del CSV** de
    Skool (`Price` y `Recurring Interval`): el disparador de Zapier no los trae (`MIGRACION-DYNAMO.md`
    §8), así que quien llegue solo por Zapier sale sin plan («—») hasta el siguiente export.
  - `GET /api/admin/panel/invitador`: interruptor y su historial, avisos (tope 0, frecuencia de más de 7
    días), reloj (siguiente salida, si toca, última y próxima corrida), cupo de hoy, envíos de hoy por
    origen y resultado, cargas del CSV, por revisar, altas de los últimos 14 días, los 50 envíos más
    nuevos y los atorados.
  - El prefijo es `/api/admin/panel` y no `/api/admin/costos` (como proponía R1) para que la prueba de
    la puerta enumere todo el panel sin mezclarlo con el admin viejo (`/api/admin/resumen`…).
- **Lecturas:** `pipeline/dynamo/panel.py`. Solo lee; reúsa `costos.del_mes`, las llaves de
  `pipeline/dynamo/invitaciones.py` y las funciones de `pipeline/invitaciones.py` (`corte_del_dia`,
  `toca_correr`, `atorados`…), así que dice lo mismo que el bot.
- **Pruebas:** `tests/test_panel_admin.py` (39) y el desglose por día y el filtro por herramienta en
  `tests/test_dynamo_costos.py`: la puerta en todas las rutas, que no escribe nada, que
  cuadra con `invitaciones_miembros_vigentes` y con `invitaciones_gastado_desde`, y que un fallo de
  DynamoDB no saca ni el mensaje ni correos. Los datos se arman con los escritores reales.
- **Front:** `os/src/screens/Admin.tsx` en `#/admin` (fuera de «Tu espacio», no depende de la sesión de
  la demo, y sin el botón «Escenarios» de la demo, que tapaba la barra). Lógica en `os/src/lib/admin/`
  (`api.ts`, `formato.ts`, `tipos.ts`, con `admin.test.ts`), la gráfica en
  `os/src/components/GraficaDias.tsx` y la muestra en `os/src/data/muestraAdmin.ts` (correos
  `@ejemplo.com`; sus totales, días y miembros salen de una sola lista de llamadas, así que cuadran).
  - **Cómo se ve (lo pidió el dueño el 7 dic):** las tres secciones en una barra a la izquierda con el
    marco de «Tu espacio» (en celular, pestañas arriba). Arriba de cada sección, en una fila, el mes y la
    herramienta (solo costos; «Todas las herramientas», «COI»…) y «Actualizar». En costos, las cuatro cifras se eligen; la elegida sale en una gráfica de
    columnas día a día que ocupa 2/3 del ancho, con el total del mes en dólares en su esquina superior
    derecha; el otro 1/3 es el costo por miembro (nombre, correo y costo total del mes), del uso más
    reciente al más viejo. Sin textos de «solo lectura», ni la etiqueta del mes, ni aviso de muestra.
    Con una herramienta elegida no va la tabla «Por herramienta» (sería una fila igual a las cifras). Si
    no caben en un renglón, los selectores bajan (nunca menos de 220 px); en celular, uno por renglón.
  - **Miembros (lo pidió el dueño el 8 dic):** en la fila de arriba, el periodo por **fecha de ingreso**:
    Hoy, Última semana (7 días contando hoy), Último mes (30) y Total (por defecto). Un ingreso de
    «mañana» cuenta como de hoy: la fecha va en UTC y de las 18:00 a medianoche en hora centro el UTC ya
    es el día siguiente. Las cuatro cifras se cuentan sobre el periodo (`resumir()` en `formato.ts`, con
    las mismas reglas que el servidor; con Total da su `resumen`, lo fija una prueba). La lista abre en
    «Todos» (la primera pestaña), va del ingreso más reciente al más viejo y se enseña de 10 en 10
    («Cargar 10 más»). El periodo y la paginación son en el navegador: el servidor ya manda a todos.
  - **Comunicación y Grabaciones (8 dic):** dos secciones más en la barra (y en las pestañas del celular),
    después de Invitador. Por ahora solo enseñan que su contenido falta definir: el dueño dará los
    detalles. No tienen API ni datos de muestra (nada de filas inventadas); en `Admin.tsx` son
    `Seccion`, no `Vista`, hasta que lean algo del servidor.
  - **Qué enseña:** 200 lo real; 403 nada; sin API detrás (Vite solo, o un servidor estático) la muestra,
    sin aviso; 503 `no_nube` es un error con el texto del servidor, ya no la muestra: sin aviso, un admin
    la tomaría por lo real; cualquier otro error, el texto del servidor. Al actualizar, lo anterior se
    queda a media luz hasta que llega lo nuevo.
- **Visto de punta a punta:** el `os/dist` compilado junto al router real sobre DynamoDB falso, con
  Playwright, en escritorio y teléfono: las tres secciones con datos, la gráfica 2/3 y la lista 1/3, el
  mes alineado con «Actualizar», el tooltip con el ratón y con las flechas, sin desbordar en 390 px y
  sin errores en la consola.

---

## 2. Los datos: dónde vive cada cosa

Cinco tablas de DynamoDB por entorno, en modo bajo demanda. Prefijo `aws-media-os-dev` en dev y
`aws-media-os` en prod; el código lo lee de `OS_TABLAS`. Todas usan `pk` / `sk` de texto. Definición:
`pipeline/dynamo/tablas.py`. Diseño completo: `MIGRACION-DYNAMO.md` §2.

### 2.1 Lo que ya tiene filas [V]

| Tabla | Filas | Lo que el admin puede mostrar |
|---|---|---|
| `miembros` | `pk=<correo en minúsculas>`, `sk=MIEMBRO`: nombre, plan, categoría, precio, ingreso, `visto_en` (está en el export vigente), `estado` (ok / revisar / excluido), `sub` si ya tiene cuenta. Índice `por_sub` | La lista de miembros, quién tiene cuenta y quién no («Sin conectar»), quién espera aprobación |
| `actividad` | `pk=<correo>`, `sk=<fecha UTC>#INVITACION#<id>`, `tipo=INVITACION`: paso 0 a 3, origen, resultado. Índices `por_tipo` y `por_aprobar` (este, vacío: es la cola futura de R1–R7) | La historia de invitaciones y recordatorios de cada persona |
| `sistema` | `INTERRUPTOR#invitaciones` (historial; vale el último), `CARGA` (cada carga del CSV), `CUPO` (envíos vivos por día), `IP#…` (con caducidad), `COSTO#AAAA-MM` (el contador) | El estado del invitador, la última carga y los costos |
| `herramientas` | `pk=<sub>`: `COI` (usos de HOY, sin historial), `PROMPT#…`, `PROMPT_CLAVE#…`, `FIJADOS` | Cuántos prompts guardó cada quien. De COI, mejor el contador de costos (trae llamadas por mes) |
| `clases` | `pk=<id>`, `sk=CLASE`, más filas candado | Ya lo usa la pestaña Clases |

Los encabezados de `pipeline/dynamo/invitaciones.py`, `coi.py`, `biblioteca.py`, `clases.py` y
`costos.py` documentan cada llave y cada campo. Léelos antes de leer filas a mano.

### 2.2 Lo que todavía no existe (lo necesita casi toda la Fase 3)

Planeado en `MIGRACION-DYNAMO.md` §1.D:

- **El avance del OS** (paso actual, ficha, medallas y estado: nuevo, sin empezar, arrancó, constante,
  enfriándose, dormido, terminó) va en la fila de `miembros`.
- **Lo que hace cada miembro** («Su historia») va en `actividad`.
- **Los mensajes R1 a R7,** por aprobar e historial, van en `actividad`, con el índice `por_aprobar`.
- **El último resultado del panel** (para calcular por diferencia al abrir, D-H5) va en `sistema`. No hay
  cálculo cada hora.

**El avance ya tiene escritor (OS·44, 13 dic 2026):** `PUT /api/os/avance` (`server/os_avance_api.py`)
lo guarda en la fila del miembro, campos `os` (texto, para, nivel, busca, camino por id, horas,
armado, sencillo, hechos, misiones, cerrados y las 4 llaves de la ficha), `os_version`,
`os_actualizado`, `os_empezo` y `os_avanzo` (la última vez que subió `hechos`: con eso se calcula
«enfriándose»). Cada vez que `hechos` sube deja en `actividad` una fila `<instante>#PASO#<nn>`,
`tipo=PASO`, con `de` y `a`. Las medallas y el estado del panel no se guardan: se calculan de
esos campos. El detalle está en el encabezado de `pipeline/dynamo/avance.py`.

Lo demás (los mensajes R1 a R7 y el último resultado del panel) no tiene
escritor todavía: lo escribe el back de la Fase 1 («Fase 1 · Lógica / back» en `FASES.md`).
**No inventes filas que nadie escribe.** Una pantalla de Fase 3 se puede maquetar con datos
de muestra, pero se conecta cuando exista quien escriba esas filas.

### 2.3 Estado de los entornos (7 dic 2026)

- **Dev:** `OS_BACKEND=dynamo` entra con el PR
  [Ivenaccip/aws-media#210](https://github.com/Ivenaccip/aws-media/pull/210) y el deploy de
  `aws-media-api-dev` (M4). Hasta ese deploy, dev sigue leyendo Aurora.
- **Prod:** sigue en Aurora hasta M5.
- **Consecuencia:** un endpoint nuevo que solo sabe leer DynamoDB tiene que responder 503
  `{"codigo": "no_nube", …}` cuando `db.os_backend() != "dynamo"`, igual que clases responde 503 en
  local con JSON.

---

## 3. Lo que se va del admin de hoy

| Vista | Por qué se va | Qué se hace |
|---|---|---|
| 1 · Ingresos | Lee créditos (`monedero*`), que se apagan (OS·45) | Nada: las tablas van a S3. El dueño define el panel nuevo |
| 2 · Costos | Lee `costes` de Aurora (Langfuse + la app de edición) | La reemplaza la vista de costos de IA sobre el contador (R1) |
| 3 · Flujo | Lee `proyectos_gen` (la app de edición) | Nada: se va con la app de edición |
| Botón «sincronizar» | Langfuse → `costes` | Se apaga con la Aurora de prod |

**Mientras Aurora siga viva en un entorno,** las vistas viejas siguen funcionando ahí. No las borres
antes de que el dueño apague esa Aurora. Escóndelas o quítalas en el mismo cambio que suelta Aurora de
ese entorno (R4).

---

## 4. Decisiones del dueño

| # | Pregunta | Propuesta |
|---|---|---|
| D-H1 | ¿En cuál de las dos apps vive el admin nuevo: **el OS** (`os/`, la app nueva del miembro) o **el Estudio** (`web/estudio/`, la de hoy)? | **Decidido (7 dic 2026): en el OS, que reemplaza al Estudio.** Una ruta `/admin` que solo ve el grupo `admin` (y lo que se defina para `coach`). Mide lo que el miembro hace en el OS (pasos, ficha, medallas) con los mismos datos y componentes. **En el Estudio no se construye nada nuevo**, ni pestañas temporales. Mientras el OS no esté publicado (D-H6), los costos se ven con `tools/costos_os.py` |
| D-H2 | ¿Qué entra primero? | Lo que ya tiene datos reales: costos de IA (R1), miembros del export (R2), invitador en solo lectura (R3) |
| D-H3 | ¿El invitador se maneja desde el panel? | **Las altas de pago van a llegar por Zapier** (`MIGRACION-DYNAMO.md` §8; en pausa al 7 dic 2026, la invitación oficial va en prod). Zapier solo trae el alta: lo demás del invitador sigue igual y vive en el sistema (el tope de 50 correos al día de Cognito, el bot que invita y manda los recordatorios, los que quedan en «revisar», y el CSV cada 3 días para las bajas y los de $0 que Zapier no avisa). Por eso el panel **no carga nada**: es un monitor de solo lectura (qué altas llegaron y por dónde, a quién se invitó, quién espera por el tope, quién está en revisar). Aprobar, excluir y cambiar el modo, después y con confirmación |
| D-H4 | ¿Qué ve y qué hace el rol coach? | **[DUEÑO] Lo define con la sesión que construya el admin.** Viene de la sección 14 del lienzo v6 («Primer día y vista de coach»): alguien del equipo que da seguimiento a miembros. En el lienzo ve Miembros y Mensajes, aprueba mensajes, ve las reglas sin cambiarlas y no ve dinero ni costos. Propuesta técnica: un grupo `coach` de Cognito y un `es_coach()` junto a `es_admin()` en `server/auth.py`; cada router declara si deja pasar a `coach`, y la prueba que recorre las rutas verifica que `coach` no entra a costos, invitador ni a nada que escriba reglas |
| D-H5 | ¿Cuándo se calculan los números? | **Decidido (7 dic 2026): al abrir el panel. Sin tareas programadas** (nada que corra cada hora sin que nadie lo vea). Mientras sea rápido, se suma todo al abrir: con ~400 miembros es leer tablas chicas. Si una vista se pone lenta, se calcula **por diferencia, también al abrir**: se guarda el último resultado con su hora en `sistema` y al abrir se suma solo lo nuevo desde entonces. Eso sirve para lo que solo se agrega (eventos de `actividad`); lo que cambia (el estado de un miembro) se recalcula por miembro. Dos admins abriendo a la vez no deben contar doble: la escritura del resultado va condicionada a la versión anterior. Los costos ya no necesitan cálculo: el contador suma en cada llamada |
| D-H6 | ¿Cómo se publica el OS y cómo entra la gente? Hoy `os/` no tiene deploy, ni login, ni back | **[DUEÑO]** Lo que existe: el Estudio se compila dentro de la imagen del API (`Dockerfile`: `web/` → `web/dist`) y lo sirve el mismo API (`server/web.py`), con la sesión de Cognito del pool de siempre. Propuesta: el OS igual, en la misma imagen y el mismo dominio, para que el admin use la misma sesión y el mismo grupo `admin` sin CORS ni otro login. Es el prerrequisito de todo lo que se vea en pantalla |
| D-A1 a D-A3 | Beneficios por nivel, dónde sale el aviso dentro del OS, si el admin edita o solo mide | En `ADMIN-V6.md` §5 |
| D-H7 | ¿El API puede leer la lista de cuentas de Cognito (`ListUsers` de su pool)? | **[DUEÑO]** Hoy el rol del API solo tiene `AdminGetUser` y `AdminCreateUser`, y `tests/test_entornos.py` lo fija así. Sin `ListUsers` el panel no puede enseñar **lo que haría el bot hoy** (`tools/invitaciones.py hoy`) ni el «ya salieron hoy» exacto del bot, que también mira las cuentas del pool (y en prod, las del pool hermano). Por eso R3 lo dice y manda a la consola. Si se aprueba: agregar `ListUsers` sobre el pool propio (y el hermano en prod) en `infra/stacks/api.py`, cambiar esa prueba, y que `panel.invitador` llame `worker.invitador.tomar_foto`. Es leer los correos y estados de todas las cuentas desde el API: solo lo ve el grupo `admin` |
| — | Cómo se junta «la sesión del panel» | **[DUEÑO]**: lo va a definir. No construir sin su indicación |

---

## 5. Cómo se escribe un endpoint de admin aquí

1. **Un router propio con el permiso en el router,** como `server/clases_admin_api.py`. Sigue su
   catálogo de errores (`no_admin` 403, `no_nube` 503) y agrega su ruta a la prueba que recorre
   `app.routes` (`tests/test_clases_admin.py` es el modelo).
2. **Regístralo en `server/app.py` ANTES del mount de `static/`** (al final del archivo). Si no, la ruta
   cae en StaticFiles y devuelve un 404 en HTML.
3. **Las lecturas van en `pipeline/dynamo/`.**
   - Lo que solo necesita el panel va en un módulo nuevo, por ejemplo `pipeline/dynamo/panel.py`. Aurora
     se va, así que no hace falta su gemelo en `db.py`.
   - Usa los ayudantes de `pipeline/dynamo/base.py`: `tabla()`, `consultar_todo()`, `recorrer_todo()`
     (scan, solo para tablas chicas como `miembros`), `limpio()` (Decimal → int/float) y `texto_utc()`.
4. **Fechas y montos:**
   - El día de las cuotas es el de México (`base.dia_mexico`).
   - El mes de los costos es el de UTC (`costos.mes_de`).
   - Los precios salen SOLO de `tools/pricing.json` y se escriben «$0.21 dólares», nunca «centavos».
5. **Respuestas:**
   - `Cache-Control: no-store`.
   - Nada de texto de personas ni correos en los logs; los ids sí.
   - Un correo se muestra en la pantalla, nunca en el log.
6. **Permisos de AWS:** las Lambdas del API ya tienen lectura y escritura en las 5 tablas
   (`ACCIONES_OS` en `infra/stacks/estado_os.py`, aplicado en `infra/stacks/api.py → _estado_os`).
   Leer o escribir ahí no pide CDK nuevo.
7. **Pruebas:**
   - La fixture `os_dynamo` de `tests/conftest.py` da un DynamoDB falso (moto) con las 5 tablas reales
     y un reloj fijable (`os_dynamo.reloj("2026-12-07 18:00:00+00")`).
   - Copia el estilo de `tests/test_dynamo_costos.py`.
   - Fechas siempre relativas a hoy: dos pruebas se rompieron este mes por fechas fijas que ya pasaron.
   - El código debe correr en Python 3.10, que es la versión de la imagen.

**El front:**

- **Va en `os/` (D-H1):** usa sus componentes (`os/src/components/ui.tsx`) y su estilo (`app.css`). Datos
  de muestra primero y el endpoint después. Pruebas con Vitest.
- **No toques `web/` ni `static/`:** el Estudio se va. Lo único que se hace ahí es soltar las vistas viejas
  cuando el dueño apague Aurora (R4).

---

## 6. Plan en rebanadas (propuesta, sujeta a D-H2 y D-H6)

| # | Qué | Datos | Listo cuando |
|---|---|---|---|
| R1 | **Hecho (7 dic).** Costos de IA del mes: total, por herramienta y por miembro (con correo), selector de mes, aviso si `sin_precio` > 0; cifras que se eligen para la gráfica día a día, costo por miembro por uso reciente y selector de herramienta. `GET /api/admin/panel/costos?mes=AAAA-MM&herramienta=coi` sobre `costos.del_mes()` | Reales (el contador) | Falta verlo en dev: la llamada de un COI hecho a mano (necesita D-H6 y el deploy de M4) |
| R2 | **Hecho (7 dic).** Miembros: lista con plan, estado, ingreso, si tiene cuenta y su última invitación. Filtros: todos (por defecto), en el export, sin cuenta, nunca invitados, por revisar, fuera del export; búsqueda por nombre o correo; periodo de ingreso (hoy, semana, mes, total); de 10 en 10. `GET /api/admin/panel/miembros` | Reales (`miembros` + `actividad`) | Cuadra con el export vigente y los «revisar» de `tools/invitaciones.py estado` (lo fija la prueba). «Tiene cuenta» ver §8 |
| R3 | **Hecho (7 dic), sin «lo que haría el bot».** Invitador en solo lectura: modo, tope, cada cuántos días, historial, cargas del CSV, cupo de hoy, envíos de hoy por origen, recientes, atorados, por revisar y altas (CSV hoy; Zapier cuando se conecte). Sin botón de cargar. `GET /api/admin/panel/invitador` | Reales (`sistema` y `actividad`) | El cupo cuadra con `invitaciones_gastado_desde` (lo fija la prueba). «Lo que haría el bot» espera D-H7 |
| R4 | **Soltar las vistas viejas** (Ingresos, Costos, Flujo) en el entorno cuya Aurora se apaga | — | El dueño confirma el apagado de ese entorno |
| R5+ | **Fase 3 del v6:** Pulso, Activación, Miembros con estados, Miembro, Mensajes, Contenido, Beneficios y sesiones | De muestra hasta que exista el back de avance (2.2) | Por definir con el dueño |
| R6 | **Clases en el OS:** la misma pantalla de hoy (crear, editar, subir video, archivar) sobre `/api/admin/clases`, sin cambiar el back | Reales (ya migradas) | Hace lo mismo que la pestaña 4 de hoy; antes de apagar el Estudio |
| Coach | El grupo `coach`, `es_coach()` y qué rutas deja pasar cada router | — | El dueño define qué ve (D-H4) y la prueba de rutas lo verifica |

---

## 7. Operación y seguridad

- **Claves:** las API keys van en `.env` (copia de `.env.example`), que nunca se comitea. Las claves de
  Skool, Zapier o AWS las pega el dueño donde van; nunca en el chat ni en el repo.
- **⚠️ El `.env` de la máquina del dueño es de PROD.** Un agente que importe `pipeline/` desde un worktree
  lo hereda. Antes de correr algo que lea o escriba datos, fija `OS_TABLAS=aws-media-os-dev` (y, si aún
  toca Aurora, los ARNs de dev). **Nada de POST contra prod.** Las herramientas de consola
  (`aurora_a_dynamo.py`, `costos_os.py`) toman el prefijo de `--entorno`, no del `.env`.
- **Despliegues y merges:** `cdk deploy` y el merge de PRs los corre el dueño. Los deploys de
  `aws-media-api-*` y `aws-media-jobs-*` van con `IMAGE_TAG` fijado. El comando exacto está en
  `MIGRACION-DYNAMO.md` §4, «Los comandos, en orden».
- **Ramas:** `claude/*` → PR → `dev` → PR → `main`. El CI (`.github/workflows/docker.yml`) corre las
  pruebas dentro de la imagen y solo entonces publica `dev-<sha>` (dev) o `latest` (main).
- **Windows:** el dueño trabaja en cmd. Un comando por línea, desde la raíz del repo, con
  `venv\Scripts\python`.
- **Privacidad:** el panel muestra correos y nombres de miembros, así que solo lo abre el grupo `admin`
  (y `coach`, con lo que defina el dueño en D-H4; nunca dinero ni costos). Los mensajes automáticos que cambien lo que dice el aviso de
  privacidad (`static/privacidad.html`) esperan a que el dueño cambie ese texto.

---

## 8. Trampas conocidas

- **El token no trae el grupo nuevo** hasta que la persona cierra sesión y vuelve a entrar.
- **En local sin Cognito todos son admin** (1.5).
- **`db.usuario_actual()` revienta en el camino público,** a propósito: un anónimo nunca es «el piloto».
- **El correo en DynamoDB está en minúsculas;** en Aurora estaba como venía del export. Compara siempre en
  minúsculas.
- **Un miembro sin cuenta no tiene `sub`.** Sale como «Sin conectar», no como error.
- **Las fechas de DynamoDB son texto UTC con 6 decimales** (`2026-12-07 18:00:00.000000`). Ordenar el
  texto es ordenar el tiempo; no las conviertas a la hora local antes de ordenar.
- **moto no es atómico entre hilos** sin el candado que pone `os_dynamo`. Para pruebas de carreras, usa
  esa fixture.
- **`tests/test_e2_medicion.py` falla en Python 3.12 o más nuevo** (cambió `sum()`); en CI (3.10) pasa. No
  es tuyo.
- **En los routers, las rutas de segmento fijo van antes de las de `/{id}`.**
- **«Tiene cuenta» (el `sub` en `miembros`) hoy solo lo escribe la copia desde Aurora (M3,
  `tools/aurora_a_dynamo.py`).** Una cuenta que se cree después en Cognito no llega a esa fila hasta que
  alguien la escriba (el login del OS o el back de la Fase 1). Hasta entonces, R2 la enseña «Sin
  conectar» aunque ya pueda entrar.
- **API Gateway corta a los 30 s y la Lambda a los 29 s.** Si una vista se acerca a ese corte, pasa al
  cálculo por diferencia al abrir (D-H5). Nada de tareas programadas.

## 9. Altas y bajas de Skool (16 dic 2026)

**Qué es.** StickyHive ve la comunidad de Skool y avisa a la plataforma cuando alguien entra, se va,
cancela o regresa. **Zapier sale del todo** (decisión del dueño, 16 dic: «quitaremos zapier y vamos a
dejar a sticky hive»). En las bajas, la plataforma **solo lo anota** en la fila del miembro. El panel junta esos avisos con el export
del CSV y enseña **«Bajas por revisar»**. Suspender es a mano, con un botón y una confirmación: así lo
dice el aviso de privacidad («revisamos a mano quién sigue en la comunidad»). **Nadie se suspende solo.**

**Quién va en «Bajas por revisar»** (`pipeline/dynamo/skool_eventos.py`, `es_baja`): tiene cuenta, no
está suspendida y salió de Skool sin regresar después. «Salió» es que StickyHive avisó `member_churned`,
o que el export vigente ya no la trae. «Regresar» es volver a pagar (`member_renewed`) o volver a entrar
(`member_joined`). Quien solo canceló conserva el acceso hasta su fecha y todavía no cuenta.

**El alta** (`member_joined`, `skool_eventos.alta`) crea la fila si no existe, o la completa, con el
formato de la carga del CSV:
- pk = correo en minúsculas, sk = `MIEMBRO`; `visto_en` = la hora del aviso, así entra al export
  vigente hasta la siguiente carga.
- **Lo del CSV gana:** `estado`, `creado`, `nombre` e `ingreso` solo se escriben si la fila no los tiene.
- Sin plan ni categoría: StickyHive no los trae y la siguiente carga los llena. **El bot no invita a
  quien no tiene plan** (`pipeline/invitaciones.py`), y `/acceso` tampoco le sirve: solo manda clave
  nueva a quien ya tiene cuenta en Cognito. Hasta la siguiente carga del CSV la persona no tiene cómo
  entrar; el login con código (OS·40, de Fase 1) es lo que cerraría ese hueco.
- `ingreso` es la hora en que llega el aviso: el disparador no trae la fecha de entrada (StickyHive
  revisa Skool cada ~11 min). El CSV la corrige.
- Un correo con dominio sospechoso («gmial.com») entra en `revisar`, como en la carga del CSV.
- Nunca escribe `sub` ni crea la cuenta en Cognito.
- Un alta repetida no cambia nada. Cuenta como nueva solo si la fila nunca tuvo `skool_entro`, o si
  se fue después de su última entrada y esta llega después de esa salida.

En el panel, la columna Export dice «Entró por StickyHive · fecha» hasta que llega una carga del CSV.

**Las piezas**

| Qué | Dónde |
|---|---|
| Recibe los avisos (pública para Cognito; la puerta es el secreto) | `POST /api/skool/eventos`, `server/skool_eventos_api.py` |
| Anota en `miembros` (idempotente; un aviso viejo no pisa uno nuevo) | `pipeline/dynamo/skool_eventos.py` |
| Suspender y reactivar (solo grupo `admin`, por el router) | `POST /api/admin/miembros/suspender` y `/reactivar`, `server/miembros_admin_api.py` |
| Permisos de Cognito de la Lambda del API | `infra/stacks/api.py` (`AdminDisableUser`, `AdminEnableUser`, `AdminUserGlobalSignOut`) |
| La pantalla | `os/src/screens/Admin.tsx`, `os/src/lib/admin/miembros.ts` |
| Pruebas | `tests/test_skool_bajas.py`, `os/src/lib/admin/miembros.test.ts` |

Campos nuevos en la fila de `miembros` (texto UTC, como `visto_en`): `skool_entro`, `skool_se_fue`, `skool_cancela`,
`skool_acceso_termina`, `skool_regreso`, `skool_tarjeta`, `skool_id`, `suspendido_en` y `reactivado_en`.
La carga del CSV no los toca y ellos no tocan lo del CSV. Un aviso de baja de un correo que no tiene
fila no crea la fila: responde `sin_miembro`. Solo el alta crea filas.

**Lo que manda StickyHive.** Una automatización por evento, con la acción **«Send Custom Webhook»**
(`webhook_custom`). Solo viajan el correo, la fecha y el id de Skool, más el secreto (en el alta,
también el nombre):

```json
{"secreto": "<SKOOL_EVENTOS_SECRETO de ese entorno>", "evento": "member_churned",
 "correo": "{{member.email}}", "cuando": "{{member.churned_at}}", "skool_id": "{{member.id}}"}
```

| Disparador | `evento` | `cuando` | extra |
|---|---|---|---|
| Member Joined | `member_joined` | (no lleva) | `"nombre": "{{member.name}}"` |
| Member Churned | `member_churned` | `{{member.churned_at}}` | — |
| Member Cancelling | `member_cancelling` | (no lleva) | `"acceso_termina": "{{member.access_ends_at}}"` |
| Member Renewed | `member_renewed` | `{{member.reactivated_at}}` | — |
| Card Declined (opcional) | `member_card_declined` | `{{member.billing_declined_at}}` | — |

`member_reactivated` **no** es de pagos (es alguien callado que vuelve a publicar): no se anota. El
endpoint acepta el secreto también en el encabezado `Authorization: Bearer`, y busca cada campo hasta
dos niveles adentro, por si StickyHive envuelve el JSON. Una fecha que no se puede leer, o del futuro,
vale la hora en que llegó el aviso.

**El secreto.** Uno distinto por entorno, en SSM como `SKOOL_EVENTOS_SECRETO` (`tools/ssm_env.py`). Sin
él, el endpoint responde 503 `no_disponible`. La Lambda lo lee al arrancar, así que se sube **antes**
del deploy. Comandos para dev, en cmd desde `D:\aws-project`, uno por uno:

```
venv\Scripts\python -c "import secrets; print('SKOOL_EVENTOS_SECRETO=' + secrets.token_urlsafe(32))" > .env.skool.local
venv\Scripts\python tools\ssm_env.py --entorno dev --env .env.skool.local --dry
venv\Scripts\python tools\ssm_env.py --entorno dev --env .env.skool.local
```

`.env.skool.local` ya lo ignora git (`.env.*.local`). Ese archivo lleva **solo** esa clave: `ssm_env.py`
sube todas las claves de la lista blanca que encuentre en el archivo que le des.

**Orden para dev**

1. Subir el secreto de dev (arriba).
2. Deploy de `aws-media-api-dev` (trae los permisos nuevos de Cognito). Lo corre el dueño.
3. En StickyHive, revisar la pantalla de la integración de webhook: si deja poner un encabezado, el
   secreto puede ir ahí y no en el JSON.
4. Probar **solo con el botón de prueba de StickyHive** contra la URL de dev. Las automatizaciones de
   verdad apuntan solo a producción.
5. En el panel de dev, ver que la persona de prueba aparece en «Bajas por revisar» (bajas) o con
   «Entró por StickyHive» (alta).

Producción la lleva «Prod MAIN» (otro secreto, el de prod). Las automatizaciones se crean **apagadas**
y el dueño las prende.

**Sin verificar:** si «Member Joined» también avisa de los miembros de $0 (FAI; el CSV del 16 dic trae
139). Se ve con la prueba en dev. Si no avisa, esos siguen llegando solo por el CSV.

**Privacidad.** Los avisos de StickyHive son datos nuevos sobre los miembros. El texto del aviso de
privacidad que lo menciona es del dueño (`static/privacidad.html`).

---

## Referencias

| Qué | Dónde |
|---|---|
| Reglas del repo | `CLAUDE.md` |
| Plan por fases y Fase 3 | `docs/os-v4/FASES.md` |
| Admin del lienzo v6, ajustes y D-A1 a D-A3 | `docs/os-v4/ADMIN-V6.md` |
| Migración a DynamoDB, comandos, D-M1 a D-M4, Zapier (§8) | `docs/os-v4/MIGRACION-DYNAMO.md` |
| Admin de hoy (front) | `web/src/pantallas/admin/`, `web/estudio/admin/index.html`, `static/admin.html` |
| Admin de hoy (back) | `server/admin_api.py`, `server/clases_admin_api.py`, `server/auth.py` |
| Tablas y llaves | `pipeline/dynamo/tablas.py` y el encabezado de cada `pipeline/dynamo/<sección>.py` |
| Contador de costos | `pipeline/dynamo/costos.py`, `tools/costos_os.py`, `tests/test_dynamo_costos.py` |
| Panel nuevo (R1–R3) | `server/panel_admin_api.py`, `pipeline/dynamo/panel.py`, `tests/test_panel_admin.py`, `os/src/screens/Admin.tsx`, `os/src/lib/admin/`, `os/src/data/muestraAdmin.ts` |
| Invitador | `tools/invitaciones.py`, `pipeline/invitaciones.py`, `worker/invitador.py` |
| Altas y bajas de Skool (§9) | `server/skool_eventos_api.py`, `pipeline/dynamo/skool_eventos.py`, `server/miembros_admin_api.py`, `tests/test_skool_bajas.py` |
| Permisos de las Lambdas sobre las tablas | `infra/stacks/estado_os.py` (`ACCIONES_OS`), `infra/stacks/api.py` (`_estado_os`) |
| Entornos (prefijos, `os_dynamo`) | `infra/entornos.py` |
| Front del miembro | `os/` (`src/data/contenido.ts`, `src/lib/ficha.ts`, `src/state/store.tsx`) |
| Diseño de `web/` | `docs/DISENO.md` |
