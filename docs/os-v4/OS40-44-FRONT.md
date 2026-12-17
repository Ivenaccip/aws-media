# OS·40 y OS·44 — el front del OS (Panel)

Lo que hace `os/` con el back de Fase 1. Los contratos del back son `OS40-ENTRAR.md` (entrar) y
`server/os_avance_api.py` (avance). Este doc solo cuenta el lado del navegador.

## Real o muestra

`os/src/screens/Entrar.tsx` pregunta `/api/auth/config`:
- `activo: true` (el OS servido junto al API, con Cognito) → **lo real** (OS·40);
- sin API (Vite solo) o sin Cognito → **la muestra** de siempre (`MIEMBROS` de `data/contenido.ts`,
  cualquier código entra). Así el prototipo sigue funcionando sin back.

En lo real no hay «Crear cuenta»: la cuenta se crea con el código (`nueva-clave`).

## Entrar (OS·40)

Cliente: `os/src/lib/entrar.ts`. Pantallas y rutas:

| ruta | pantalla | llamada |
|---|---|---|
| `#/entrar` | Encuentra tu lugar | `buscar`, **al pulsar Buscar**, no letra por letra (tope de 60 al día por IP) |
| `#/eres` | ¿Eres tú? | «Tengo contraseña» o «Es mi primera vez u olvidé mi contraseña» → `codigo` |
| `#/clave` | Entra con tu contraseña | `clave`; «Olvidé mi contraseña» → `codigo` |
| `#/codigo` | Escribe tu código | `nueva-clave`; «Mandar otro código» con cuenta regresiva de 60 s |

- La persona elegida (`ref`, «Ana L.», el mes) se guarda en `sessionStorage` para que una recarga
  no la pierda. Nunca el correo: el front no lo ve.
- `sin_acceso`, `en_revision`, `solo_lista_blanca` → «Te ayudamos en Skool», sin otro paso.
- `no_encontrado` → de vuelta a buscar. `espera` (429) → a la pantalla del código con la cuenta
  regresiva. `clave_creada` → a `#/clave` con «Tu contraseña ya quedó».
- Los textos de error son los del servidor, tal cual.

## La sesión

`os/src/lib/sesion.ts`, con las **mismas llaves que `static/auth.js`**: `auth_id_token` y
`auth_refresh_token` en `localStorage`, y la cookie `token`. El API la lee de la cookie (el OS se
sirve junto al API, D-H6). El OS, el Estudio y el panel comparten la sesión.

- `mantener()`: cada minuto y al volver a la pestaña, si al id_token le quedan menos de 5 min, lo
  renueva en `/oauth2/token` del pool (lo mismo que `auth.js`; Fase 1 verificó que el
  `refresh_token` de `AdminInitiateAuth` sirve ahí).
- Al arrancar, la sesión del OS vale solo si el correo del token es el del estado guardado. Si no,
  se apaga (los tokens son de otra persona, o es la sesión de la demo).
- «Cerrar sesión» (`Cuenta.tsx`) borra los tokens de este navegador. El avance ya está en el API.
- El nombre que se ve es el de la búsqueda («Ana L.»). El plan sigue como en la demo: no hay
  endpoint que lo dé (OS·42).

## El avance (OS·44)

Cliente: `os/src/lib/avance.ts`; sincroniza `os/src/state/store.tsx`.

- **Viaja solo lo que la persona elige y lleva** (`CAMPOS`): texto, para, nivel, busca, camino,
  horas, armado, sencillo, hechos, misiones, cerrados, y la ficha (sus 4 datos, ya leídos del
  texto). Nombre, correo y plan no. Todo va recortado a los topes del back (uno de más es un 422).
- **Al entrar:** `GET`. Si hay algo guardado, se junta con lo del navegador sin perder progreso:
  lo elegido sale de lo guardado; los pasos hechos son los más, y las misiones y avisos cerrados,
  los de los dos. Si no hay nada guardado, se sube lo del navegador.
- **Al cambiar algo:** `PUT` 1.2 s después del último cambio, con la `version` que dio el API.
- **409 `version_vieja`** (otro equipo guardó en medio): se junta lo de este equipo con lo `actual`
  y se vuelve a subir con la versión nueva.
- **401:** renueva el token una vez y reintenta; si sigue el 401, a Entrar con «Tu sesión venció».
- **Otros errores** (503, sin conexión): un solo aviso y reintentos a los 5, 15, 30 y 60 s.
- Sin API detrás, no sincroniza: el avance se queda en `localStorage` como antes.

## Pruebas

- `os/src/lib/entrar.test.ts`, `avance.test.ts`, `sesion.test.ts` (Vitest).
- Recorrido en Chromium con el API simulado: buscar, sin resultados, contraseña mala, código malo
  («Te quedan 2 intentos»), código bueno → tokens guardados → `GET` y `PUT` del avance con la
  cookie → al recargar trae lo guardado.
- **Falta la prueba en dev** con «Prueba Cuarenta» (el miembro de prueba de Fase 1). Necesita el
  código que llega al alias del dueño, o la contraseña que ya creó.
