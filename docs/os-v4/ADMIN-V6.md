# Administrador (fase 3): lo que tomamos del v6, alineado a la app de hoy

Fuente: el mismo lienzo de claude.ai del que salió este plan (artifact
`ef53f158-4f53-4091-86ff-fde71cced5a4`), que ya va en **«Experiencia guiada v6»**.
Se revisó solo su parte de administrador: secciones 12, 13 y 14, más las dos
pantallas de celular del admin. Se comparó contra la vista de miembro de `os/`
tal como quedó el 5 dic 2026 (Inicio versión C, Mi perfil con medallas, aviso de
sesión abajo a la derecha).

**En corto:** el admin v6 se puede tomar casi completo. Hay 10 ajustes de texto
y datos para que hable de nuestra app (§2), 8 cosas que nuestra app ya tiene y el
admin no mide (§3), 3 piezas que dependen de algo que la vista de miembro todavía
no tiene (§4) y 3 decisiones para el dueño (§5). Nada de esto se construye
todavía: es fase 3.

---

## 1 · Se toma tal cual

| Sección del admin v6 | Qué hace | Por qué ya empata con la app |
|---|---|---|
| **Pulso** (30 y 7 días) | % de quienes tienen roadmap que avanzaron un paso, cifras de Skool y del OS, «6 cosas para hoy», las 387 personas por estado | Mide pasos, roadmaps y canjes: lo mismo que el miembro hace en Inicio, Mi roadmap y Beneficios |
| **Activación** (30 y 7 días) | Embudo de 6 puertas: entró a Skool → entró al OS con su correo → contó su caso → armó su roadmap → primer paso en 72 h → activo en la semana 2; cohortes por semana | Es nuestro flujo: Entrar (correo + código) → Cuéntanos → rompecabezas → primer paso |
| **Miembros** y **Miembro** | 7 estados (Nuevo, Sin empezar, Arrancó, Constante, Enfriándose, Dormido, Terminó), filtros, su historia y qué sigue | La ficha que muestra (su meta, de dónde parte, su tiempo, lo que le frena, su camino) son nuestras 4 llaves de `lib/ficha.ts` más el camino. «Enfriándose» (7 a 14 días) cuadra con el Inicio «Llevas 12 días sin avanzar» |
| **Mensajes** | Las 7 reglas (R1–R7), topes, por aprobar, historial y detalle de cada regla con grupo de control | Los disparadores (sin roadmap, sin primer paso, 7 días sin avanzar, paso 4, paso 16) salen del mismo avance que ya guarda la app |
| **Contenido** | Clases más asignadas y terminadas, lo que se quedó sin clase, cómo le va a la IA | «Fallan 2,1 %» son los que terminan en nuestra versión sencilla (cuando la IA no contesta) |
| **Primer día** y **coach** | Estados vacíos y el rol coach (solo Miembros y Mensajes, reglas en solo lectura) | No dependen de la vista de miembro |
| **Preguntas a la clase** (en el panel, 24 dic 2026) | Total, cuántas por cobertura, las preguntas (texto, día, cobertura y clases que salieron) con filtro por cobertura y «Ver más», y las clases que más salen. Arriba, las que las clases no contestan. El texto lo escribe la gente: se pinta como texto | Lee `GET /api/admin/preguntas` (back de Fase 1, contrato confirmado el 24 dic: filtro `?cobertura=`, página siguiente `?desde=<siguiente>` con cursor opaco y 50 por página; `por_cobertura` de los últimos 30 días y sin filtro, de ahí sale el total general; `total` y `por_clase` con el filtro). Si «Ver más» falla (p. ej. 422 `desde_invalido`), ofrece «Cargar desde el principio». Solo lectura, sin nombres; fuera de local y sin back lo dice, sin muestra |
| **Nombre de la llama** (ya en el panel, 24 dic 2026) | Votos, quiénes vieron la ventana, conteo de Lama / Lami / Otro y los nombres propuestos (como texto) | Lee `GET /api/admin/llama` (back de Fase 1); solo lectura, se cierra el 15 ene 2027 |

---

## 2 · Se ajusta para que diga lo que hoy hace la app

| # | En el admin v6 | En nuestra app hoy | Cambio en el admin |
|---|---|---|---|
| 1 | «Aviso dentro del OS: aparece arriba de **Mi perfil**»; historia: «Entró a **Mi perfil**, vio su siguiente paso» | Lo del día a día es **Inicio**; Mi perfil es tu foto y tus medallas | Decir **Inicio** en los dos lugares |
| 2 | Sesiones: Onboarding los lunes, Creando Contigo miércoles y viernes, Masterclass el primer sábado; «Sesión de hoy, 7:00 p. m.» | Onboarding lunes y jueves; Creando Contigo martes, miércoles y viernes; Masterclass el día 15; 6:00 p. m. CDMX (7:00 p. m. Bogotá y Quito). Es de muestra en los dos | Usar el mismo calendario y la hora de CDMX; cuando llegue el calendario real de Skool, de ahí salen los dos |
| 3 | Asistencia: «Toques en **«Entrar»**» | El aviso de la esquina tiene el botón **«Ir al evento en Skool»** | Medir los toques en ese botón y llamarlo así |
| 4 | Pulso: «3 búsquedas sin resultado en la **Bóveda**»; Contenido: «lo que más buscan» | La Bóveda es fase 2. Lo que sí existe es **«Pregúntale a la clase»** (Herramientas › Central) | «3 preguntas sin respuesta en Pregúntale a la clase» y «lo que más le preguntan a la clase» |
| 5 | Pasos de muestra propios («Elegir tu camino», «Publicar tu primer contenido»…) en la cola de aprobación y en la historia | Nuestros 16 pasos de muestra (la repostería: «Arma tu primer COI», «Dicta diez textos para tus fotos»…) | Usar la misma muestra, para que un mensaje R3 o R4 se lea igual que el paso que ve el miembro |
| 6 | Historia: «Ficha con 14 de 18 respuestas» | La ficha tiene 4 datos (meta, de dónde partes, tiempo, freno) y marca el que falta | «Ficha con 4 de 4 datos» o «Le faltó: lo que le frena» |
| 7 | Canjes: Blotato «Beneficio de socio», Namecheap «Descuento con código», sin plan | Hostinger VPS y Hostinger son para todos; Blotato, Namecheap y el Club Anual, solo plan anual | Poner el plan de cada uno, igual que en Beneficios |
| 8 | R7 · Temporada terminada: botón «Elegir mi siguiente camino» | Al terminar, Inicio dice «Armar mi temporada 2» y «Publicar mi resultado en Skool» | Mismo texto en el correo |
| 9 | R3 · «tu primer paso dura 15 minutos» | El primer paso de muestra dura 20 min; cada paso trae sus minutos | Usar la variable `{min}` del paso, no un número fijo |
| 10 | R6 · Hito de cuatro pasos: «Llevas 4 de 16 pasos» | Al completar el paso 4 se cierra la semana 1 y la medalla **Constancia** sube a bronce | Que el aviso lo diga: «Tu medalla Constancia ya es bronce» |

---

## 3 · Lo que nuestra app ya tiene y el admin v6 no mide

| Lo que ve el miembro | Dónde va en el admin | Qué muestra |
|---|---|---|
| **Tareas por hacer** de Inicio (conectar Skool, roadmap, primera tarea, presentarse, WhatsApp, primera sesión, primer beneficio) | Activación, debajo del embudo | % que completó cada una y cuál se queda más veces sin hacer |
| **Medallas** de Mi perfil (6, de bronce a diamante) | Miembro (sus 6 medallas en chico) y Contenido (las medallas y sus 4 umbrales, hoy en `MEDALLAS` de `contenido.ts`) | Cuántas personas tiene cada medalla en cada nivel |
| **Lo que has construido** (Inicio) | Historia del miembro: «Completó el paso 5 · dejó *La foto de tu pastel estrella*» | Lo que dejó cada paso (`obra` en `PASOS`) |
| **Pregunta del día** (Inicio; apagada desde el 24 dic 2026) | Contenido | Las preguntas por clase y % de acierto: si casi todos fallan, la clase no se entendió |
| **Invita y gana** (Inicio y menú de tu cuenta; desde el 24 dic 2026 abre los referidos de Skool) | Pulso, una cifra más, o Beneficios y sesiones | Personas que entraron con un enlace y la recompensa (hoy «Ganas el 50% de la mensualidad de cada persona que invites, mientras siga inscrita»; también en Inicio) |
| **Cuenta nueva sin conectar** (el aviso «Todavía no vemos tu correo en la comunidad») | Miembros: un estado más, «Sin conectar» | Quién entró al OS con un correo que no está en Skool, para escribirle |
| **Bajar mi ritmo** (Inicio, cuando se enfría) | Historia del miembro | «Bajó su ritmo de 5 a 3 horas»: explica por qué se frenó sin estar dormido |
| **Ligas de cada sesión** (`EVENTO_URL`: Onboarding, Creando Contigo, Masterclass) | Beneficios y sesiones | Un lugar para pegar la página de Skool de cada evento, que hoy está en el código |

---

## 4 · Del admin v6 que depende de algo que la vista de miembro aún no tiene

- **Beneficios por nivel** (nuevo en v6): los 7 beneficios del club (Notion,
  TikTok Ads, n8n, Zendesk, ElevenLabs, GoHighLevel, Apollo) se abren con plan
  anual **y** nivel de Skool, llegan por webhook, y el admin cambia el nivel de
  cada uno. Nuestra app tiene el **Club Anual Irremplazable** como un solo
  catálogo para plan anual, sin niveles. Ver D-A1.
- **«A quién empuja la llama»** (mensuales con el nivel ya ganado, anuales a
  pocos puntos del siguiente nivel): solo tiene sentido con beneficios por nivel.
- **El aviso dentro del OS** de R2, R3 y R6: la app no tiene todavía dónde
  mostrarlo. Ver D-A2.
- Lo que ya sabíamos que es back: el grupo de control del 10 %, Skool una vez al
  día por Zapier, la cola de mensajes de Skool que manda una persona.

---

## 5 · Decisiones para el dueño

| # | Pregunta | Propuesta de Claude |
|---|---|---|
| D-A1 | ¿Tomamos los beneficios por nivel del v6? | Tomar el webhook del club y que llene el catálogo del Club Anual, sin niveles por ahora. Los niveles cambian la pantalla de Beneficios del miembro: decidirlo junto con el leaderboard (fase 2), que es de donde sale el nivel |
| D-A2 | ¿Dónde sale el aviso dentro del OS (R2, R3, R6)? | En Inicio, arriba de «Tu siguiente tarea», con el mismo ancho que el aviso «Todavía no vemos tu correo», y se cierra con una ✕ |
| D-A3 | ¿El admin solo mide, o también edita? | Que edite lo que hoy está fijo en el código: preguntas del día, medallas y umbrales, ligas de sesiones y lo que deja cada paso (`contenido.ts`), y la recompensa de Invita y gana. Lo demás, solo medir |
