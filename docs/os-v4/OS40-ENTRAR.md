# OS·40 — Entrar al OS con código al correo (contrato del back)

Estado: **back en dev y probado (17 dic 2026).** Entró a dev con el PR #239 (`3995068`) y se
desplegó con `IMAGE_TAG=dev-3995068…`. La prueba de punta a punta pasó con un miembro de prueba de
la lista blanca:
- buscar;
- el código llegó por Resend desde hola@;
- `nueva-clave` creó la cuenta y devolvió tokens;
- el `refresh_token` renovó en `/oauth2/token` (lo que hace `auth.js`);
- `clave` entró con la contraseña.

**La pantalla entró a dev con el PR #241** (Panel: `os/src/screens/Entrar.tsx`; detalle en
`docs/os-v4/OS40-44-FRONT.md`). Falta probarla en dev con el miembro de prueba, después de desplegar
`aws-media-api-dev` con la imagen de dev que ya la trae.

**El aviso 2026-12-17 entró a dev con el PR #240.** Antes de prod faltan:
- la clave de Resend de prod;
- en el aviso, el texto de StickyHive y la frase de §3 «fuera de la plataforma»;
- anunciar el aviso nuevo en la comunidad.

**Miembro de prueba en dev:** «Prueba Cuarenta» (búscalo por ese nombre), con un alias del dueño de
la lista blanca y su cuenta en el pool de dev. Sirve para probar la pantalla. Cuando ya no haga
falta, se borran la fila de `aws-media-os-dev-miembros` y el usuario del pool de dev.

Código: `server/os_entrar_api.py` (rutas), `pipeline/entrar.py` (reglas y Resend),
`pipeline/dynamo/entrar.py` (DynamoDB). Pruebas: `tests/test_os_entrar.py`,
`tests/test_entornos.py` (permisos y variables del CDK).

## El flujo

1. **Encuentra tu lugar.** La persona escribe su nombre (≥ 3 letras) o su correo completo.
   Ve `nombre` («Ana L.») y `desde` («2026-10»). Nunca el correo.
2. **¿Eres tú?** Toca su resultado. El front guarda el `ref` (opaco, 24 caracteres hex).
3. Dos botones:
   - **«Tengo contraseña»** → `POST /clave` → tokens.
   - **«Es mi primera vez / olvidé mi contraseña»** → `POST /codigo` → pantalla de código.
4. **Código + contraseña nueva** → `POST /nueva-clave` → tokens.

Con los tokens, el front hace lo mismo que `static/callback.html`: `auth.guardarTokens(d)`
(`static/auth.js`), con `d` = el objeto `tokens` tal cual (mismas llaves que `/oauth2/token`:
`id_token`, `access_token`, `refresh_token`, `expires_in`, `token_type`).

## Las rutas

Todas: `POST`, **`Content-Type: application/json` exacto**, cuerpo ≤ 2 KB, **sin** `Authorization`
(son públicas). Respuesta con `Cache-Control: no-store`.

| ruta | cuerpo | 200 |
|---|---|---|
| `/api/os/entrar/buscar` | `{"texto": "ana lo"}` | `{"resultados": [{"ref", "nombre", "desde"}], "mas": bool}` (+ `"texto"` si está vacío) |
| `/api/os/entrar/codigo` | `{"ref"}` | `{"estado": "enviado", "minutos": 10}` |
| `/api/os/entrar/clave` | `{"ref", "clave"}` | `{"estado": "listo", "tokens": {…}}` |
| `/api/os/entrar/nueva-clave` | `{"ref", "codigo", "clave"}` | `{"estado": "listo", "tokens": {…}}` o `{"estado": "clave_creada"}` |

- `buscar`: máximo 5 resultados; `mas: true` = hay más, que escriba su apellido. El nombre exacto va
  primero. `desde` puede ser `null`. Sin resultados trae `texto` para mostrar tal cual.
- `nueva-clave` → `clave_creada`: la contraseña ya quedó pero no pudo entrar sola. Llévala a
  «Tengo contraseña».
- `codigo` acepta «123 456» o «123-456».

## Errores

`{"detail": {"codigo", "texto", …}}`. **`texto` está listo para mostrarse**; el front decide por
`codigo`.

| HTTP | codigo | qué hace el front |
|---|---|---|
| 400 | `cuerpo_invalido` | bug del front |
| 400 | `texto_corto` | se queda en buscar |
| 400 | `codigo_invalido` | no son 6 números |
| 400 | `clave_debil` (+ `campo: "clave"`) | el `texto` dice qué le falta; **el código sigue sirviendo** |
| 401 | `clave_incorrecta` | ofrece «olvidé mi contraseña» |
| 401 | `codigo_incorrecto` (+ `intentos_restantes`) | lo muestra |
| 403 | `sin_acceso` | fin; escribir en Skool |
| 403 | `solo_lista_blanca` | solo en dev |
| 404 | `no_encontrado` | vuelve a buscar (el `ref` ya no aparece) |
| 409 | `sin_clave` | no tiene contraseña: manda a pedir código |
| 409 | `en_revision` | fin; escribir en Skool |
| 410 | `codigo_vencido` | pide otro |
| 429 | `espera` (+ `segundos`) | cuenta regresiva para «Reenviar» |
| 429 | `limite`, `limite_persona`, `sin_intentos`, `bloqueada`, `sin_cupo` | muestra `texto` |
| 503 | `no_disponible` | «inténtalo más tarde» |

## Reglas

- **Quién aparece:** no excluido, no suspendido, y en Skool hoy (export vigente o alta de
  StickyHive sin baja posterior) o ya con cuenta (`sub`).
- **Quién puede crear cuenta:** en Skool hoy y con estado `ok`. **No se pide plan.**
  `revisar` → `en_revision`.
- **Cambiar contraseña:** quien ya tiene cuenta habilitada.
- **El código:**
  - 6 números, vale 10 minutos, 5 intentos.
  - Uno por minuto, 3 al día por persona.
  - Tope del día para todos: 90, por `ENTRAR_TOPE_DIA` en SSM; el plan gratis de Resend manda 100.
  - Pedir otro anula el anterior.
  - Solo se guarda su HMAC.
- **Límite por IP y día:** buscar 60, código 10, clave 20, nueva-clave 30.
- **La cuenta:**
  - Si no existe, se crea en Cognito **sin** el correo de Cognito, con la contraseña definitiva.
  - Si ya había entrado antes, se cierran sus otras sesiones.
  - El `sub` se anota en `miembros` (OS·78).
- **A quién sale el código:**
  - prod: a todos (`ENTRAR_A_TODOS=1`);
  - dev: solo la lista blanca del invitador (`ENTRAR_PERMITIDOS`), con «[dev]» en el asunto;
  - sin ninguna de las dos variables, a nadie.
- **Correo:** Resend, desde `hola@irremplazables.xyz` (decisión del dueño). La clave es
  `RESEND_API_KEY` en SSM de dev. Nada del correo, del código ni de la contraseña llega al log.

## Lo que hace el dueño

1. ✅ Fusionar el PR a dev (#239, 17 dic 2026).
2. ✅ `cdk deploy aws-media-api-dev aws-media-jobs-dev` con `IMAGE_TAG` fijado (desde la Linux, con
   `--exclusively`). Cambió tres cosas:
   - el permiso IAM (`AdminInitiateAuth`, `AdminSetUserPassword`);
   - los flujos del cliente `web` (agregó `ALLOW_ADMIN_USER_PASSWORD_AUTH`; el cliente es el mismo
     y su id no cambió);
   - la variable `ENTRAR_PERMITIDOS`.
3. ✅ Probar con un correo de la lista blanca: buscar, pedir el código, crear la contraseña y
   entrar.
4. ✅ El `refresh_token` de `AdminInitiateAuth` renueva en `/oauth2/token`: el front no necesita
   otro camino para renovar.
5. **Antes de prod:**
   - **Clave de Resend de prod** en `/media-ivenaccip/env/RESEND_API_KEY`. Es otra clave, distinta
     de la de dev. Sin ella el código responde 503.
   - **Aviso de privacidad:** aprobado por el dueño (17 dic 2026) y aplicado en las dos copias
     como versión 2026-12-17 (`docs/os-v4/BORRADOR-AVISO-PRIVACIDAD.md`, bloque «Aplicado»). Entró
     a dev con el PR #240. Faltan tres cosas:
     - anunciarlo en la comunidad antes del deploy de prod (sección 12 del aviso);
     - el renglón de StickyHive, que redacta Panel y decide el dueño;
     - la frase de §3 que dice que la lista de miembros vive «fuera de la plataforma»: ya vive en
       DynamoDB.
   - **Plan de Resend:** se queda el gratis (decisión del dueño, 17 dic 2026). Los 153 sin cuenta
     no entran de golpe, y el tope de 90 códigos al día cuida el cupo de 100.
