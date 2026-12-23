# Mi roadmap (opción A) — el front

Lo que hace `os/` con los roadmaps que aprobó el dueño el 23 dic 2026 (`BORRADOR-ROADMAPS-A.md`).
Los datos y la ruta del API son de Fase 1 (`media/library/aula/roadmaps.json`); este doc solo cuenta
el lado del navegador.

## De dónde salen los pasos

Cliente: `os/src/lib/roadmap.ts` (`useRoadmap(camino)`).

- **Lo real:** `GET /api/os/roadmap/{camino}` → `{camino, version, pasos}`: 16 pasos, 4 por semana
  (back: `server/os_roadmap_api.py`). Cada paso: `s`, `t`, `m`, y si aplica `leccion`, `h` (herramienta que abre), `ent` (entrega), `premio` (el
  regalo), `obra` (`{tipo, t}`, lo que suma a «Lo que has construido») y `clase` (`{leccion_id,
  titulo, curso, url | null, inicio_s}` o `null` en una tarea o la entrega).
- **Se revisa antes de pintarlo** (`aPasos`): el `camino` es el pedido, son 16 pasos, la semana `s`
  de cada uno cuadra con su lugar (4 y 4), y cada uno trae título y minutos. Si no, «Tu roadmap
  llegó incompleto». Una herramienta o un tipo de obra que el OS no tiene se quita sin romper la
  pantalla.
- **Un paso de clase sin datos** (trae `leccion` pero `clase: null`, porque la tabla de clases
  todavía no tiene esa lección) dice «Clase del Aula», sin «Ver clase»; no se ve como tarea.
- **«Ver clase»** solo si la liga se puede abrir: `http(s)` y sin `POR-LLENAR` (`ligaSegura`, la
  misma de «Pregúntale a la clase»). Abre Skool en otra pestaña. Hoy `claude-101-01` (paso 9 de
  «Desde cero») no tiene liga en prod: no sale el botón.
- **Errores:** `401` por el estado → renueva el token una vez y vuelve a pedirlo; si no se pudo,
  «Tu sesión venció» con «Entrar otra vez». Lo demás (`503 no_disponible`, un 404, sin conexión, una
  página que no es JSON) → «No pudimos traer tu roadmap» con el `texto` del servidor, «Intentar otra
  vez» y «Avisar en Skool».
- **Una vez por camino** y carga de página: Inicio, Mi roadmap, Herramientas y la ficha usan lo
  mismo.
- **La muestra** (la repostería de `data/contenido.ts`) solo sale en local y sin API, como Entrar.
  Fuera de local nunca: si la ruta no existe todavía, la pantalla dice que no pudo traerlo.

## Las pantallas

- **Mi roadmap:** los pasos del camino; cada uno dice «Curso · Clase · minutos», «Tarea sin clase»
  o «Entrega de la semana». La ayuda de abajo dice que el roadmap es el del camino y que cambiar de
  camino vuelve los pasos a 0.
- **Semanas sin fechas:** «Semana 1 · pasos 1 al 4» … «Semana 4 · pasos 13 al 16» (`semanaTxt`),
  también en el rompecabezas de «Armando». Cada parte va con espacios que no cortan: si no cabe en
  un renglón, solo se corta junto a «·».
- **Inicio:** tu siguiente tarea, «Lo que has construido» y «Lo siguiente» salen del mismo roadmap.
  Mientras llega no se pinta nada inventado; si falla, el mismo aviso con «Intentar otra vez».
- **Herramientas:** «Paso N de tu roadmap» junto a la herramienta que usas pronto, y el aviso de COI
  dice en qué paso lo usas.
- **Ficha, paso 3:** la cuenta de semanas sale de los minutos del roadmap de ese camino.

## Cambiar de camino y la muestra

Decisiones del dueño (23 dic): cambiar de camino vuelve los pasos hechos a 0, y quien marcó pasos
en la muestra empieza en 0.

- **Cambiar de camino** (`eligeCamino`): en el paso 3 de la ficha, elegir otro camino pone los
  pasos en 0; volver al suyo en la misma visita los recupera. Si ya lleva pasos, un aviso lo dice
  antes. «Elegir mi camino» (paso 2) ya no cambia el camino de quien tiene roadmap: ve el
  recomendado marcado y decide.
- **Al juntar dos avances** (`junta`, al entrar o con un 409): los pasos de otro camino no se suman;
  manda el camino de la base.
- **La muestra a 0** (`SELLO`): el avance lleva `cerrados["roadmap-a"] = true` cuando sus pasos ya
  cuentan en el roadmap real. Uno sin esa marca (de antes de este cambio, en el navegador o en el
  API) se queda con 0 pasos una sola vez y se le pone la marca. Quien empieza ya la trae. El back
  la acepta como cualquier marca de `cerrados`; no hace falta cambiarlo.
- Un caso raro que queda: una pestaña vieja abierta desde antes del despliegue puede volver a subir
  el avance sin la marca; al abrir el OS nuevo, esos pasos vuelven a 0.

## Pruebas

- `os/src/lib/roadmap.test.ts` (forma del contrato, ligas, errores, semanas, `eligeCamino`, la
  muestra) y `avance.test.ts` (`sella`, `junta` con otro camino y con la muestra).
- Los 4 roadmaps aprobados (`roadmaps.borrador.json` de e2b1891, con las clases del catálogo de
  `main`) pasan enteros por `aPasos`; solo `claude-101-01` queda sin «Ver clase».
- En Chromium con el API simulado: pasos reales y semanas sin fechas, 13 «Ver clase» en «Desde
  cero», lo de la muestra a 0 con la marca, marcar un paso lo sube, Inicio y Herramientas sin otro
  `GET`, cambiar de camino y regresar, `503` con reintento, `401` con y sin renovar, rompecabezas,
  celular, fuera de local sin la ruta (error, sin muestra) y en local sin API (la muestra).
