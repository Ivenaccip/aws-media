# Borrador · los 4 roadmaps del OS (opción A)

**Estado:**
- 22 dic 2026, segunda vuelta, con las notas del dueño aplicadas.
- «Crear audiencia» queda **pendiente** hasta procesar el curso nuevo de edición con Claude.
- Ningún miembro lo ve todavía.
- Cuando el dueño lo apruebe, Fase 1 lo pasa a `media/library/aula/roadmaps.json` con su validador. Mientras,
  la versión en datos es `docs/os-v4/roadmaps.borrador.json`.

## Cómo se armó

- **La opción A**, que eligió el dueño el 22 dic: un roadmap revisado por camino, el mismo para todos los del
  camino. No usa Claude por persona.
- **Clases:**
  - salen de `tools/prueba_caminos.py`, que corrió el dueño el 22 dic contra `aula-v1`, de las lecciones fijas
    de la semana 1 y de las notas del dueño;
  - la columna «De dónde» dice el origen de cada una.
- **Forma:**
  - 16 pasos por camino, 4 por semana;
  - un paso es una clase, una tarea sin clase o la entrega;
  - la entrega es opcional, como máximo una por semana y al final (nota del dueño: «un ejercicio como
    máximo»).
- **Títulos y minutos:**
  - los títulos los redacté yo, de 60 caracteres o menos;
  - los minutos son un estimado;
  - la liga y el título de la clase los pone el servidor desde la tabla de clases.
- **Herramientas:**
  - solo «abre COI» y «abre Biblioteca de prompts»;
  - el COI guarda lo que armas en «Míos» de la Biblioteca;
  - el regalo (el COI) va en el primer paso con COI de cada camino.

## Cambios por las notas del dueño (22 dic)

- **Desde cero:**
  - semana 1: sin entrega; entra Flash Básico 3;
  - semana 2: la entrega lleva a la Biblioteca para guardar los 3 prompts;
  - semana 3: sin entrega; entra Prompting 4 («Role prompting»);
  - semana 4: la skill se crea con COI.
- **Mi negocio:**
  - semana 1: más clases (Flash Básico 2); el COI y la entrega quedan en un solo paso;
  - semana 2: en lugar de la entrega, la clase para instalar Claude Chrome, al inicio de la semana;
  - semana 3: en lugar de la entrega, la clase Claude Cowork 8 («Empecemos a aplicar»);
  - semana 4: sale la plantilla de seguimiento y entra WhatsApp 4 («conectores y API»), para que cada quien
    arme su propio bot.
- **Vender IA:**
  - semana 1: entra Flash Básico 2 y sale la entrega;
  - semana 2: sale el proyecto de Claude 101 y entra una tarea con la Biblioteca; la entrega es el brief de
    marca de un cliente con el prompt «Idea y marca»;
  - semana 3: la entrega es armar la oferta, el paquete que vas a vender;
  - semana 4: sale todo lo del servidor (DigitalOcean y n8n) y entra marketing para promocionar la oferta.

## Lo que falta decidir o hacer

1. **«Crear audiencia»:** pendiente del curso de edición con Claude. Las tablas de abajo son las de la primera
   vuelta.
2. **«Vender IA» suma cursos.** Para la semana 4 entran «Marketing y Creación de Contenido con IA» y
   «Blotato». En `caminos.json` cambian:
   - los cursos del camino;
   - el tema de la semana 4: propongo «Promociona tu oferta»;
   - su texto de búsqueda.

   Eso lo hace Fase 1 en dev, junto con el roadmap.
3. **Sin liga en prod:** Claude 101 lección 1 (paso 9 de «Desde cero»). Hasta que tenga su liga, no muestra
   «Ver clase».
4. **No hay un tipo «Video»** en «Lo que has construido»: los pasos de video no suman ahí.
5. **Decisiones del contrato**, con mi recomendación:
   - fechas de las semanas: quitarlas y dejar «Semana 1, 2, 3, 4»;
   - si alguien cambia de camino: sus pasos hechos vuelven a 0;
   - corregir un roadmap publicado: solo textos y clases;
   - quien ya marcó pasos en la muestra: decisión tuya.

## Los 4 roadmaps

## Empezar desde cero (`desde-cero`) · 470 min en total (7.8 h)


**Semana 1 · Entiende cómo piensa la IA**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende qué es la IA generativa | Flash Básico 2: IA generativa | 25 | — | a mano |
| 2 | Descubre cómo se entrena la IA | Flash Básico 3: Centros de datos y entrenamiento | 25 | — | RAG 0.928 (nota del dueño) |
| 3 | Descubre cómo lee la IA lo que le escribes | Flash Básico 4: Cómo entiende la IA | 25 | — | RAG 0.975 |
| 4 | Aprende cuánto recuerda la IA de tu chat | Flash Básico 5: Cuánto recuerda la IA | 25 | — | a mano |

**Semana 2 · Escribe mejores prompts**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | — | RAG 0.850 |
| 6 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | RAG 0.864 |
| 7 | Sube de nivel tus prompts | Prompting 8: Prompting avanzado | 40 | — | RAG 0.557 |
| 8 | Guarda en tu biblioteca tres prompts con COI | — (entrega) | 30 | abre Biblioteca de prompts; construye: Tres prompts con COI, guardados (Entrega) | entrega |

**Semana 3 · Dale contexto a Claude**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Conoce Claude y lo que puede hacer por ti | Claude 101 1: Introducción ⚠️ sin liga en prod | 20 | — | RAG 0.926 |
| 10 | Conoce los límites de Claude | Claude 101 4: Límites | 20 | — | a mano (en lugar de claude-101-03, el índice) |
| 11 | Dale un rol a Claude para que entienda tu trabajo | Prompting 4: Role prompting | 30 | — | a mano (nota del dueño: otra clase) |
| 12 | Crea un proyecto con tus instrucciones | Claude 101 5: Instrucciones, projects y skills | 45 | construye: Tu proyecto en Claude (Proyecto) | RAG 0.978 |

**Semana 4 · Crea tu primera skill**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Entiende qué es una skill | Claude 101 6: Skills | 25 | — | RAG 0.970 |
| 14 | Prueba las skills que ya trae Claude | Claude 101 7: Skills prediseñadas | 25 | — | a mano |
| 15 | Crea tu primera skill con COI | Claude 101 8: Editar skills | 45 | abre COI; construye: Tu primera skill (Proyecto) | RAG 0.956 (nota del dueño: con COI) |
| 16 | Tu primera skill, probada con una tarea real | — (entrega) | 30 | construye: Tu skill probada (Entrega) | entrega |

## IA en mi negocio (`mi-negocio`) · 540 min en total (9.0 h)


**Semana 1 · Las bases y qué se repite en tu negocio**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende qué es la IA generativa | Flash Básico 2: IA generativa | 25 | — | fija |
| 2 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 3 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | — | fija |
| 4 | Usa COI para listar lo que se repite en tu negocio | Prompting 3: Estructuras de prompting | 40 | abre COI; regalo; construye: Lo que se repite en tu negocio, en un COI (COI) | fija (nota del dueño: junta el COI y la entrega) |

**Semana 2 · Pon a Claude a trabajar por ti**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Instala Claude en tu navegador | Claude Chrome 2: Descarga de Claude Chrome | 20 | — | a mano (nota del dueño: clase, no entrega) |
| 6 | Mira lo que Claude puede hacer por ti | Claude Chrome 4: Cosas que Claude hace por ti | 25 | — | RAG 0.979 |
| 7 | Enséñale a Claude cómo trabajas | Claude Chrome 6: Enseña a Claude | 45 | construye: Tu forma de trabajar, grabada para Claude (Proyecto) | RAG 0.895 |
| 8 | Pon a Claude a investigar por ti | Claude Chrome 8: Claude investiga por ti | 30 | construye: Tu primera investigación hecha por Claude (Texto) | RAG 0.757 |

**Semana 3 · Programa tus tareas**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Instala Claude Cowork en tu computadora | Claude Cowork 2: Claude Cowork en nuestro computador | 30 | — | a mano |
| 10 | Programa tu primera tarea en Cowork | Claude Cowork 5: Programa tus tareas | 40 | construye: Una tarea que se hace sola (Automatización) | RAG 0.979 |
| 11 | Programa una tarea en Claude Chrome | Claude Chrome 7: Claude Chrome programado | 40 | construye: Tu tarea programada en Chrome (Automatización) | a mano |
| 12 | Aplica Cowork a una tarea de tu negocio | Claude Cowork 8: Empecemos a aplicar | 40 | — | a mano (nota del dueño: clase, no entrega) |

**Semana 4 · Atiende por WhatsApp 24/7**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Arma tu propio bot con Builder Bot | Vende 24/7 en WhatsApp 2: Builder Bot | 45 | — | RAG 0.790 |
| 14 | Conecta tu bot con conectores y API | Vende 24/7 en WhatsApp 4: Builder Bot: conectores y API (4 y 5) | 45 | — | RAG 0.613 (en lugar de la plantilla) |
| 15 | Prueba tu bot en WhatsApp | Vende 24/7 en WhatsApp 6: Prueba en WhatsApp | 30 | construye: Tu bot de WhatsApp (Automatización) | RAG 0.414 |
| 16 | Tu bot contestando tres preguntas reales | — (entrega) | 30 | construye: Tu bot contestando (Entrega) | entrega |

## Vender IA a clientes (`vender-ia`) · 530 min en total (8.8 h)


**Semana 1 · Las bases para venderle a otros**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende qué es la IA generativa | Flash Básico 2: IA generativa | 25 | — | fija |
| 2 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 3 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | — | fija |
| 4 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | fija |

**Semana 2 · Lo que Claude hace por tus clientes**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Guarda en tu biblioteca los prompts para tus clientes | — (tarea sin clase) | 20 | abre Biblioteca de prompts | tarea sin clase (nota del dueño) |
| 6 | Mira lo que Claude puede hacer por tus clientes | Claude Chrome 4: Cosas que Claude hace por ti | 25 | — | RAG 0.976 |
| 7 | Investiga el negocio de un cliente con Claude | Claude Chrome 8: Claude investiga por ti | 30 | construye: La investigación de tu cliente (Texto) | RAG 0.607 |
| 8 | Arma el brief de marca de un cliente con «Idea y marca» | — (entrega) | 40 | abre Biblioteca de prompts; construye: El brief de marca de tu cliente (Texto) | entrega |

**Semana 3 · Arma un bot de WhatsApp**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Arma tu bot con Builder Bot | Vende 24/7 en WhatsApp 2: Builder Bot | 45 | — | RAG 0.862 |
| 10 | Conecta tu bot con conectores y API | Vende 24/7 en WhatsApp 4: Builder Bot: conectores y API (4 y 5) | 45 | — | RAG 0.553 |
| 11 | Prueba tu bot en WhatsApp | Vende 24/7 en WhatsApp 6: Prueba en WhatsApp | 30 | construye: Tu bot de demostración (Automatización) | RAG 0.538 |
| 12 | Arma tu oferta: el paquete que le vas a vender | — (entrega) | 45 | construye: Tu oferta en paquete (Cotización) | entrega |

**Semana 4 · Promociona tu oferta** (propuesto; hoy `caminos.json` dice «Instálalo y entrégalo»)

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Crea imágenes para promocionar tu oferta | Marketing y Creación de Contenido con IA 6: Caso práctico de negocio | 40 | construye: Las imágenes de tu oferta (Imagen) | a mano (nota del dueño: marketing) |
| 14 | Haz un video corto de tu oferta | Marketing y Creación de Contenido con IA 15: Caso práctico de negocio 2 | 40 | — | a mano (nota del dueño: marketing) |
| 15 | Publica tu oferta en tus redes con Blotato | Blotato 2: Resumen | 30 | — | a mano (nota del dueño: marketing) |
| 16 | Tu oferta publicada en tus redes | — (entrega) | 30 | construye: Tu oferta publicada (Entrega) | entrega |

## Crear audiencia con IA (`audiencia`) · 525 min en total (8.8 h)


**Semana 1 · Las bases de la IA**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 2 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | — | fija |
| 3 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | fija |
| 4 | Tres ideas de publicación escritas con COI | — (entrega) | 30 | construye: Tres ideas de publicación (Entrega) | entrega |

**Semana 2 · Crea imágenes con tu estilo**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Aprende cómo se generan imágenes con IA | Marketing y Creación de Contenido con IA 2: Fundamentos de la generación de imágenes | 30 | — | a mano (en lugar de mk-contenido-03) |
| 6 | Repite el mismo estilo en todas tus imágenes | Marketing y Creación de Contenido con IA 4: Cómo replicar los mismos resultados | 40 | construye: Tu imagen con tu estilo (Imagen) | RAG 0.622 |
| 7 | Usa tus imágenes en un caso de negocio | Marketing y Creación de Contenido con IA 6: Caso práctico de negocio | 40 | construye: Tus imágenes para tu negocio (Imagen) | RAG 0.648 |
| 8 | Tres imágenes con tu estilo, listas para publicar | — (entrega) | 30 | construye: Tres imágenes con tu estilo (Entrega) | entrega |

**Semana 3 · Haz tus primeros videos**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Entiende cómo se generan videos con IA | Marketing y Creación de Contenido con IA 8: Generación de videos con IA | 30 | — | a mano |
| 10 | Haz tu primer video en Veo 3 | Marketing y Creación de Contenido con IA 12: Herramientas dentro de Veo 3 | 45 | — | a mano |
| 11 | Dale a tu video las entradas correctas | Marketing y Creación de Contenido con IA 14: Entradas en la generación de videos con IA | 40 | — | RAG 0.387 |
| 12 | Tu primer video corto para redes | — (entrega) | 30 | construye: Tu primer video (Entrega) | entrega |

**Semana 4 · Publica con constancia**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Conoce Blotato y cómo publica por ti | Blotato 2: Resumen | 25 | — | RAG 0.949 |
| 14 | Mide cómo rinden tus publicaciones | Blotato 5: Métricas | 30 | — | RAG 0.984 |
| 15 | Automatiza tus publicaciones | Blotato 6: Automatizaciones | 40 | construye: Tus publicaciones automáticas (Automatización) | RAG 0.665 |
| 16 | Una semana de publicaciones agendada | — (entrega) | 30 | construye: Una semana agendada (Entrega) | entrega |
