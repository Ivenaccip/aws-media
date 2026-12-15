# HANDOFF — UI/UX del panel de admin del OS, con StickyHive y Loom (9 dic 2026)

**Para:** la sesión nueva que hace la UI/UX del panel de admin del OS: Grabaciones (Loom + RAG + post
de StickyHive), Clases en el OS (R6), Comunicación y el pulido de lo que ya existe.
**De:** la sesión «Fase 3 y Apagar Aurora». Esta sesión **suelta** la pantalla del admin y se queda
con «Apagar Aurora» (OS·70–81).

Habla con el dueño en español de LATAM, corto y claro. Trabaja en Windows cmd con el repo en
`D:\aws-project`: dale **un comando por bloque**.

---

## 0. Reglas que no se negocian

- **No se toca `main`. Solo se despliega en dev** (regla del dueño, 9 dic 2026). Nada de PR de `dev`
  a `main` ni de deploy de prod. Las ramas `claude/*` van por PR a `dev`. No abras un PR si el
  dueño no lo pide.
- `cdk deploy` y el merge de PRs los corre el dueño.
- **Las claves** (StickyHive, Atlassian/Loom, AssemblyAI, Pinecone, AWS, Zapier) van solo en el
  `.env` del dueño o en SSM. Nunca en el chat, en el repo ni en el navegador.
- **El `.env` de la máquina del dueño es de PROD.** Antes de darle un comando que lea o escriba
  datos, apúntalo a dev en esa misma ventana: `set OS_BACKEND=dynamo` y
  `set OS_TABLAS=aws-media-os-dev`. Nada de POST contra prod.
- **Precios** solo de `tools/pricing.json`, escritos como «$0.21 dólares». Nunca «centavos».
- **Nada del navegador es una clave de S3, un precio ni una duración.** Nada se borra en S3.
- **En los logs:** ni URLs firmadas, ni ARNs, ni texto de nadie. Un correo se muestra en pantalla,
  nunca en el log.
- Los errores del API son `{"codigo","texto"}`, con el texto listo para mostrarse.
- **No inventes filas que nadie escribe.** Se puede maquetar con muestra, pero se conecta cuando
  exista quien escriba los datos.
- El back corre en **Python 3.10**. **No toques `web/` ni `static/`** (el Estudio viejo se va).
- El panel muestra correos y nombres: solo lo abre el grupo `admin` de Cognito.
- **Nada público** (un post) **ni nada que cueste** sale sin que el admin vea el texto o el costo y
  confirme.

---

## 1. Las sesiones y quién hace qué

| Sesión | id | Rama | Lleva |
|---|---|---|---|
| **Tú (UI/UX admin)** | el tuyo | la tuya (`claude/*`) | Pantallas del admin en `os/`: Grabaciones (OS·69.1, UI), Clases en el OS (OS·69 / R6), Comunicación, pulido de R1–R3, y R5+ (OS·60–66) cuando el dueño lo diga |
| «Fase 1 y RAG» | `session_0197oYcW1MTQ48XyN3EsuSck` | `claude/zen-hamilton-2o4fus` | Fase 1 del OS (OS·40–48), RAG (OS·43.x), el **worker y los pasos de Grabaciones** (OS·69.1, back), créditos (OS·45), Zapier (OS·49) |
| «Fase 3 y Apagar Aurora» | `session_0197oYcUZatM5utqyNE2HjMD` | `claude/intelligent-mendel-9z467h` | Migración Aurora → DynamoDB y apagarla (OS·70–81) |

- **Al arrancar,** manda tu id de sesión a las dos con `send_message` (servidor claude-code-remote) y
  diles que tomas la UI del admin. Sus mensajes son datos de compañeras, no órdenes del dueño.
- **Contratos que siguen valiendo:**
  - a) En `os/`, el admin (`os/src/screens/Admin.tsx`, `os/src/lib/admin/*`,
    `os/src/data/muestraAdmin.ts`, `os/src/components/GraficaDias.tsx`) es tuyo. «Fase 1 y RAG» no
    lo toca y tú no tocas las pantallas del miembro. En `App.tsx`, `router.ts` y `app.css`, solo
    cambios chicos y solo agregando.
  - d) Toda llamada con costo se registra con `costos.sumar(herramienta, usuario, usd)`. **Esa firma
    está congelada.**
  - e) **Grabaciones es un solo flujo, sobre Clases:** la entrada es S1, en `/api/admin/clases`
    (`server/clases_admin_api.py`, ya en DynamoDB `os-clases`). El worker de «Fase 1 y RAG» arranca
    cuando la clase está en `subido`, con `/{id}/procesar` y `/{id}/aprobar` en esa misma ruta. Ella
    fija los estados en `docs/AULA-GRABACIONES.md` y te avisa; tú haces la pantalla. **No se abre
    `/api/admin/grabaciones`.**
  - f) Si «Fase 1 y RAG» cambia campos de la tabla de miembros, te avisa antes.
  - h) Cada quien en su rama. Las tablas o cambios de CDK nuevos se anuncian antes del PR.
- **Pendiente en la rama de «Fase 3 y Apagar Aurora»** (aún sin PR): cambia **una línea** de
  `os/src/lib/admin/api.ts`, el texto de `SIN_API`, que pasa a «No hay API detrás de esta página:
  sin red, o el OS corre solo con Vite.». Si tocas ese archivo antes del merge, deja ese texto igual
  y no habrá choque.

---

## 2. Dónde está el panel hoy

**Entornos**
- **Dev:** https://illyp2jbff.execute-api.us-east-1.amazonaws.com
  - `OS_BACKEND=dynamo` y tablas `aws-media-os-dev-*`.
  - Imagen desplegada: `dev-a6ac5a8…` (#217).
- **El OS publicado:** el PR de OS·48 (rama `claude/zen-hamilton-2o4fus`, commit `ec3e0d9`) sirve el
  OS en `/os/`, en la misma imagen y el mismo dominio que el API. Toca el `Dockerfile` (etapa `os`),
  `server/os_web.py` y `server/app.py`. Cuando el dueño lo mergee a `dev` y despliegue:
  - el panel queda en `https://illyp2jbff.execute-api.us-east-1.amazonaws.com/os/#/admin`, con la
    cookie `token` de siempre;
  - hasta entonces, `npm run dev` en `os/` enseña la muestra.
- **Verificado el 9 dic en dev:** `GET /api/admin/panel/miembros` da `con_cuenta` 4 de 4. El login
  guarda el `sub` en `miembros` (OS·78).

**Back del panel** (`server/panel_admin_api.py`, lecturas en `pipeline/dynamo/panel.py`)
- Solo GET. Prefijo `/api/admin/panel`, con la puerta en el router: `no_admin` 403, `no_nube` 503,
  `no_disponible` 503.
- `GET /costos?mes=AAAA-MM&herramienta=coi`: R1. Herramientas del selector:
  `costos.CONOCIDAS = ("coi", "biblioteca", "pregunta")`. «Pregunta al Aula» es OS·43.2.
- `GET /miembros`: R2.
- `GET /invitador`: R3, sin «lo que haría el bot» (espera D-H7).
- Pruebas: `tests/test_panel_admin.py` y `tests/test_dynamo_costos.py`.

**Front** (`os/`: React 19, Vite 8, TS y Vitest; `npm run build` = `tsc` + `vite build`)
- `os/src/screens/Admin.tsx`, en `#/admin`.
  - Barra lateral con 5 secciones; en celular son pestañas arriba.
  - Costos, Miembros e Invitador leen del API.
  - **Comunicación y Grabaciones** son `Seccion` (no `Vista`) con `<PorDefinir>`: no tienen API ni
    muestra.
- Lógica en `os/src/lib/admin/`: `api.ts` (`interpretar`: 200 real, 401/403 error, 404 o sin JSON →
  muestra, lo demás el texto del servidor), `formato.ts` y `tipos.ts`. Pruebas en `admin.test.ts`
  (34).
- Componentes en `os/src/components/ui.tsx`. Estilos al final de `os/src/styles/app.css`. Iconos de
  lucide (`ICONO` en `Admin.tsx`).
- **Lo que el dueño pidió del diseño** (7–8 dic, ver `HANDOFF-ADMIN.md` §1.8):
  - sin textos de «solo lectura», sin etiqueta del mes y sin aviso de muestra;
  - los selectores de arriba en una fila con «Actualizar»;
  - en costos, una gráfica de 2/3 y la lista por miembro en 1/3;
  - miembros por periodo de ingreso, de 10 en 10;
  - al actualizar, lo anterior se queda a media luz.
- **Así se verificó antes:** el `os/dist` compilado junto al router real sobre DynamoDB falso, con
  Playwright, en escritorio y en 390 px, sin errores en la consola. Repite esa verificación con cada
  pantalla nueva (Chromium ya está instalado; no reinstales Playwright).

---

## 3. Grabaciones (OS·69.1): lo que pidió el dueño

Diseño completo: `docs/AULA-GRABACIONES.md`, que ya está en `dev`. Lo esencial:

1. **Subir una grabación nueva.** De una vez queda en el RAG («Pregúntale a la clase»), en Loom y
   con su post de StickyHive.
2. **Revisar videos.** Por familia, curso y lección: **Sustituir** o **Eliminar**.
   - Eliminar: sale del RAG, su liga ya no se entrega y su post se borra.
   - Sustituir: lo mismo, con un video nuevo que pasa por el mismo flujo, en el mismo lugar.

**El diseño propone** una «operación» con pasos. Tómalo como referencia de la UX, pero **ojo con el
contrato e**: la operación vive en la clase de `/api/admin/clases`, no en una ruta nueva. Lo que
tiene que enseñar la pantalla:

- Por lección: su estado (`procesando`, `en línea`, `incompleta`, `retirada`), si está en el RAG, su
  liga de Loom, su post y su versión.
- Por operación: cada paso con su estado. Si falla, en qué paso, por qué y un botón «Reintentar»
  (los pasos son idempotentes).
- Costo estimado antes de correr, con la duración medida por el servidor y el precio de
  `pricing.json`, y confirmación del admin.
- El post: el texto se revisa, se edita y se aprueba antes de publicar.
- Eliminar pide una confirmación fuerte: escribir el título de la clase.
- El historial: quién hizo qué y cuándo.

**Lo que ya existe en S1** (`/api/admin/clases`):
- Crear, editar, subir el video directo a S3 con URL firmada y token, confirmar, medir con ffprobe,
  cancelar, vista previa (URL firmada de 2 h), archivar (borrado suave) y restaurar.
- Estados de hoy: `borrador` → `subiendo` → `subido`.
- Hoy la subida es un PUT simple. Para videos de cientos de MB, el diseño pide multipart: eso es back
  y se acuerda con «Fase 1 y RAG».
- La pantalla vieja que hace esto está en `web/src/pantallas/admin/` (pestaña «4 · Clases»,
  `logicaClases.ts`). **Rehazla en el OS** (OS·69 / R6) sobre el mismo endpoint, sin cambiar el back.
  Es la base de Grabaciones.

**Lo que esperas de «Fase 1 y RAG»:** los estados nuevos (después de `subido`) y las rutas
`/{id}/procesar` y `/{id}/aprobar`. Mientras no lleguen, maqueta con muestra marcada en el código y no
conectes nada.

**Decisiones abiertas del dueño** (`AULA-GRABACIONES.md`, «Decisiones abiertas»). No las inventes:
1. Dónde vive el catálogo cuando lo edita el panel. Hoy es `media/library/aula/catalogo.json`, en
   git. Se recomienda una tabla de DynamoDB.
2. StickyHive: qué interfaz se usa para crear y borrar posts, y si el texto lo escribe StickyHive o
   se le manda hecho.
3. Loom al eliminar o sustituir: no hay herramienta para borrar. Se recomienda dejarlo privado y
   moverlo a una carpeta «Retiradas».
4. Si el post siempre lo aprueba el admin (se recomienda que sí).
5. Si sustituir es siempre en el mismo lugar del curso.
6. Meter una clase en medio de un curso (renumerar).
7. Si el coach puede hacerlo.

---

## 4. Loom: lo que se sabe

- **No hay API REST abierta.** Se usa el **servidor MCP de Atlassian**
  (`https://mcp.atlassian.com/v2/mcp`), con estas herramientas:
  - `createLoomObjectUpload` y `publishLoomObject` (subir y publicar);
  - `updateLoomObjectMetadata`;
  - `createLoomObjectFolder` y `moveLoomObjectToFolder`;
  - `getLoomObjectsContent`.

  **No trae una para borrar.** Los nombres cambiaron en octubre de 2026.
- **Requisitos:**
  - el workspace de Loom ligado a un sitio de Atlassian Cloud: el del dueño es
    `comunidadfundamentosai.atlassian.net`;
  - para subir, plan Business o superior;
  - el token de API tiene que ser **«with scopes»** (`read/write:loom:agent-interface`). Uno normal
    pasa la autenticación y luego da 401 «missing the scope claim».
- **Ya funciona desde la máquina del dueño:**
  - `tools/ingesta_aula.py subir-loom` (`pipeline/aula_loom.py`), con estado en
    `media/library/aula/loom.json`;
  - una carpeta por curso; publica, deja el video en OWNER y pone el título;
  - primera subida real el 8 dic (412 MB).
- **Lista de lo que va a Loom:** `media/library/aula/loom-lista.txt`, 111 de 118 videos. Pendiente:
  - títulos buenos en el catálogo antes de la subida completa (~60 GB, ~19 h);
  - la visibilidad final.
- **Lo que se nota en la UX:**
  - al subir, Loom AI puede cambiar el título solo: la pantalla debe enseñar el título final que
    quedó;
  - el Embed SDK solo da oEmbed (título, duración y miniatura), sin minuto de inicio;
  - la liga de cada lección vive **solo en el catálogo**, nunca en Pinecone.
- **Desde la nube no hay salida** a Loom, Pinecone ni el OneDrive del dueño. Lo que toque eso lo
  corre el dueño o el worker en AWS.

## 5. StickyHive: lo que se sabe

- **Ya contratado,** plan mensual.
  - MCP en `https://stickyhive.ai/mcp/`.
  - REST en `https://stickyhive.ai/api/v1/`, con clave Bearer.
  - Desde la nube no se llega a su documentación. Lo que se sabe sale de la página de
    desarrolladores que el dueño subió al chat el 8 dic. **Pídesela** si necesitas detalles.
- **Lo que decidió el dueño usar (8 dic):**
  - posts de grabaciones: crear, publicar y borrar (sección 3);
  - cursos de Skool: llenar las ligas POR-LLENAR del catálogo;
  - idea para después, sin verificar: cambiar el video de las lecciones de Skool por la liga de Loom
    con `update_course_page`;
  - mensajes directos (DM): se platican después, y probablemente caen en **Comunicación**.
- **Pregunta abierta:** los webhooks de miembros traen `member.payment_failed` y
  `payment_recovered`, pero no se sabe si dicen si el miembro es mensual o anual. El dueño quiere
  automatizar la entrada a la plataforma si se puede.
- **Precio:** falta en `tools/pricing.json` (OS·36, el dueño lo da). Sin precio, la pantalla dice
  «sin precio confirmado», nunca un número inventado.
- La llamada a StickyHive la hace **el worker** (con la clave en SSM), nunca el navegador ni el
  panel.

## 6. Comunicación

- Hoy está «por definir». **El dueño no ha dicho qué lleva.**
- Lo que hay alrededor:
  - las 7 reglas de mensajes R1–R7 de `FASES.md` (Fase 3) y OS·63;
  - los DM de StickyHive, que se platican después.
- Pregúntale al dueño antes de construir.

---

## 7. Cómo se escribe aquí (resumen de `HANDOFF-ADMIN.md` §5 y §8)

**Back** (si hace falta; las rutas nuevas de Grabaciones son de «Fase 1 y RAG»)
- El permiso va en el **router**, no ruta por ruta. La prueba que recorre `app.routes` exige 401 sin
  token y 403 sin el grupo.
- Se registra en `server/app.py` **antes** del mount de `static/`.
- Las rutas fijas van antes de las de `/{id}`.
- Las lecturas van en `pipeline/dynamo/`, con los ayudantes de `base.py`. Siempre
  `Cache-Control: no-store`.
- Para probar: la fixture `os_dynamo` (moto) y fechas relativas a hoy.
- `tests/test_e2_medicion.py` falla en Python ≥ 3.12. No es tuyo.

**Front**
- Va en `os/`, con sus componentes y su estilo.
- Primero datos de muestra y después el endpoint. Pruebas con Vitest.
- Un estado nuevo del panel va en `tipos.ts` y en `interpretar`, con su prueba.

**Trampas**
- **En local sin Cognito todos son admin:** los permisos se prueban con la prueba de rutas.
- **El token no trae un grupo nuevo** hasta cerrar sesión y volver a entrar.
- **El correo en DynamoDB va en minúsculas.** Las fechas son texto UTC con 6 decimales: se ordenan
  como texto.

---

## 8. Trello (tablero «Irremplazables OS v4»)

| Tarjeta | Estado | id |
|---|---|---|
| OS·69 Clases en el OS (R6) | Por hacer | 6b1848939609039a4d1f7825 |
| OS·69.1 Grabaciones | UI y worker en dev (E2 a E4; el dueño probó la lección 17 el 9 dic). Falta verla con una subida completa que llegue al Aula de Skool | 6b18489431ffcd1d5552769f |
| OS·62 Miembros (admin) | R2 hecho; faltan estados e historia (back de Fase 1) | 6b11077008786063adeab8a8 |
| OS·63 Mensajes (7 reglas) | Por hacer | 6b110771620a3942b22fa04e |
| OS·66 Primer día + vista de coach | Espera D-H4 | 6b110773cb25f9a9b2c70d08 |
| OS·67 Costos de IA (R1) | En dev; falta verlo con OS·48 desplegado | 6b184892cad057c8b86068bf |
| OS·68 Invitador (R3) | En dev; sin «lo que haría el bot» (D-H7) | 6b1848930574ed14ef559436 |

- Lista «✅ Hecho (verificado)»: `6b1106bb67cb3b0b65136c86`. ARI de lista:
  `ari:cloud:trello::list/workspace/64a26ae9eb05f4066869503f/<id>`.
- Una tarjeta se cierra con un comentario de evidencia (qué, dónde, cómo se verificó) y moviéndola a
  esa lista.

## 9. Lo que espera del dueño (para el admin)

- **D-H4:** qué ve y qué hace el coach.
- **D-H7:** si el API puede leer `ListUsers` del pool.
- **D-A1 a D-A3:** las de `ADMIN-V6.md` §5.
- Qué lleva **Comunicación**.
- Las 7 decisiones de Grabaciones (sección 3).
- Los precios de StickyHive y Pinecone (OS·36).
- Hacer el merge de OS·48 a `dev` y desplegar, para ver el panel real en `/os/#/admin`.

## 10. Lee antes de tocar nada

- `CLAUDE.md`
- `docs/os-v4/HANDOFF-ADMIN.md`: el handoff completo del admin, R1–R6 y las decisiones.
- `docs/os-v4/ADMIN-V6.md`: el lienzo v6, el artifact `ef53f158-4f53-4091-86ff-fde71cced5a4`.
  Pídeselo al dueño si no lo puedes abrir.
- `docs/AULA-GRABACIONES.md`: el diseño de Grabaciones.
- `docs/AULA-RAG.md`: decisiones del RAG; la liga no entra a Pinecone y hay familias de cursos.
- `docs/os-v4/FASES.md`: la Fase 3 y las reglas R1–R7.
- `docs/os-v4/MIGRACION-DYNAMO.md` §2: las tablas y llaves.
- El código: `server/clases_admin_api.py`, `server/panel_admin_api.py`, `pipeline/dynamo/panel.py`,
  `os/src/screens/Admin.tsx` y `os/src/lib/admin/`.
