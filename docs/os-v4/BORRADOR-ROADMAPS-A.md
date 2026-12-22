# Borrador · los 4 roadmaps del OS (opción A)

**Estado:** borrador del 22 dic 2026 para que el dueño lo revise. Ningún miembro lo ve todavía.
Cuando el dueño lo apruebe, Fase 1 lo pasa a `media/library/aula/roadmaps.json` con su validador.
Mientras, la versión en datos es `docs/os-v4/roadmaps.borrador.json`.

## Cómo se armó

- **La opción A**, que eligió el dueño el 22 dic: un roadmap revisado por camino, el mismo para todos los del
  camino. No usa Claude por persona.
- **Clases:**
  - salen de `tools/prueba_caminos.py`, que corrió el dueño el 22 dic contra el índice de prod
    (`aula-v1`), y de las 5 lecciones fijas de la semana 1;
  - la columna «De dónde» dice si cada clase salió de la búsqueda (con su puntaje), de las fijas, o si la
    elegí a mano.
- **Forma:** 16 pasos por camino. Cada semana tiene 3 pasos con clase y la entrega al final.
- **Títulos:**
  - los redacté yo, en segunda persona y de 60 caracteres o menos;
  - la liga y el título de la clase no van aquí: los pone el servidor desde la tabla de clases.
- **Minutos:** son un estimado, porque el catálogo no trae la duración de las clases. Ajústalos.
- **Herramientas:**
  - solo «abre COI» y «abre Biblioteca de prompts», porque las demás todavía no tienen pantalla;
  - el regalo (el COI) va en «Arma tu primer COI», en los 4 caminos.

## Lo que hay que revisar

1. **Semana 1 de «IA en mi negocio», «Vender IA» y «Crear audiencia».** De las 5 fijas dejé Flash Básico 4,
   Prompting 2 y Prompting 3. Quedaron fuera Flash Básico 2 («IA generativa») y Flash Básico 5 («Cuánto
   recuerda la IA»).
2. **Clases que elegí a mano**, porque la búsqueda no las trajo, o trajo un índice o una introducción:
   - Desde cero: Flash Básico 2 y 5, Claude 101 4 y 7.
   - Mi negocio: Claude Cowork 2 (instalar) y Claude Chrome 7 («programado»).
   - Vender IA: Claude 101 5.
   - Audiencia: Marketing 2, 8 y 12.
3. **Búsquedas con puntaje bajo:**
   - «Crear audiencia», semanas 2 y 3 (0.65 o menos);
   - WhatsApp en la semana 4 de «Mi negocio» (desde 0.41) y en la semana 4 de «Vender IA» (desde 0.43).
4. **Cursos que no salieron:** Claude Cowork no salió en «Vender IA» y no lo puse.
5. **Lecciones de instalación:**
   - Claude Chrome 2 («Descarga») no está en ningún camino;
   - Blotato 3 («Plataformas», conectar las cuentas) tampoco;
   - Claude Cowork 2 sí está.
6. **WhatsApp en «Mi negocio»:** de Builder Bot (2) paso a Prueba (6) sin la 4 («conectores y API»).
7. **Sin liga en prod:** Claude 101 lección 1 (paso 9 de «Desde cero»). Hasta que tenga su liga de Skool,
   ese paso no muestra «Ver clase».
8. **No hay un tipo «Video»** en «Lo que has construido». Los videos de la semana 3 de «Crear audiencia»
   solo cuentan por la entrega.

## Decisiones abiertas (de la revisión del contrato con Fase 1 y Panel)

- **Fechas de las semanas:**
  - quitarlas y dejar «Semana 1, 2, 3, 4» (recomendado);
  - o guardar el día en que cada quien empezó.
- **Si alguien cambia de camino:**
  - sus pasos hechos vuelven a 0 (recomendado);
  - o conserva el número.
- **Corregir un roadmap ya publicado:**
  - solo textos y clases, sin mover el orden ni el número de pasos (recomendado);
  - o guardar qué versión tiene cada persona.
- **Quien ya marcó pasos en la muestra de la pastelería:** ¿conserva el número que lleva o empieza en 0?

## Los 4 roadmaps

## Empezar desde cero (`desde-cero`) · 475 min en total (7.9 h)


**Semana 1 · Entiende cómo piensa la IA**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende qué es la IA generativa | Flash Básico 2: IA generativa | 25 | — | a mano (en lugar de flash-03) |
| 2 | Descubre cómo lee la IA lo que le escribes | Flash Básico 4: Cómo entiende la IA | 25 | — | RAG 0.975 |
| 3 | Aprende cuánto recuerda la IA de tu chat | Flash Básico 5: Cuánto recuerda la IA | 25 | — | a mano |
| 4 | Tu lista de 5 tareas para darle a la IA | — (entrega) | 30 | construye: Tus 5 tareas para la IA (Entrega) | entrega |

**Semana 2 · Escribe mejores prompts**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | abre Biblioteca de prompts | RAG 0.850 |
| 6 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | RAG 0.864 |
| 7 | Sube de nivel tus prompts | Prompting 8: Prompting avanzado | 40 | — | RAG 0.557 |
| 8 | Tres prompts tuyos con la estructura COI | — (entrega) | 30 | construye: Tres prompts con COI (Entrega) | entrega |

**Semana 3 · Dale contexto a Claude**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Conoce Claude y lo que puede hacer por ti | Claude 101 1: Introducción ⚠️ sin liga en prod | 20 | — | RAG 0.926 |
| 10 | Conoce los límites de Claude | Claude 101 4: Límites | 20 | — | a mano (en lugar de claude-101-03, el índice) |
| 11 | Crea un proyecto con tus instrucciones | Claude 101 5: Instrucciones, projects y skills | 45 | construye: Tu proyecto en Claude (Proyecto) | RAG 0.978 |
| 12 | Tu proyecto en Claude con el contexto de tu trabajo | — (entrega) | 30 | construye: Tu proyecto con contexto (Entrega) | entrega |

**Semana 4 · Crea tu primera skill**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Entiende qué es una skill | Claude 101 6: Skills | 25 | — | RAG 0.970 |
| 14 | Prueba las skills que ya trae Claude | Claude 101 7: Skills prediseñadas | 25 | — | a mano |
| 15 | Crea y ajusta tu primera skill | Claude 101 8: Editar skills | 45 | construye: Tu primera skill (Proyecto) | RAG 0.956 (salió en la semana 3) |
| 16 | Tu primera skill, probada con una tarea real | — (entrega) | 30 | construye: Tu skill probada (Entrega) | entrega |

## IA en mi negocio (`mi-negocio`) · 520 min en total (8.7 h)


**Semana 1 · Las bases y qué se repite en tu negocio**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 2 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | abre Biblioteca de prompts | fija |
| 3 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | fija |
| 4 | Tu lista de lo que se repite en tu negocio | — (entrega) | 30 | construye: Tu lista de lo que se repite (Entrega) | entrega |

**Semana 2 · Pon a Claude a trabajar por ti**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Mira lo que Claude puede hacer por ti | Claude Chrome 4: Cosas que Claude hace por ti | 25 | — | RAG 0.979 |
| 6 | Enséñale a Claude cómo trabajas | Claude Chrome 6: Enseña a Claude | 45 | construye: Tu forma de trabajar, grabada para Claude (Proyecto) | RAG 0.895 |
| 7 | Pon a Claude a investigar por ti | Claude Chrome 8: Claude investiga por ti | 30 | construye: Tu primera investigación hecha por Claude (Texto) | RAG 0.757 |
| 8 | Una tarea de tu negocio que ya hace Claude | — (entrega) | 30 | construye: Una tarea que ya hace Claude (Entrega) | entrega |

**Semana 3 · Programa tus tareas**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Instala Claude Cowork en tu computadora | Claude Cowork 2: Claude Cowork en nuestro computador | 30 | — | a mano |
| 10 | Programa tu primera tarea en Cowork | Claude Cowork 5: Programa tus tareas | 40 | construye: Una tarea que se hace sola (Automatización) | RAG 0.979 |
| 11 | Programa una tarea en Claude Chrome | Claude Chrome 7: Claude Chrome programado | 40 | construye: Tu tarea programada en Chrome (Automatización) | a mano |
| 12 | Dos tareas de tu negocio que se hacen solas | — (entrega) | 30 | construye: Dos tareas que se hacen solas (Entrega) | entrega |

**Semana 4 · Atiende por WhatsApp 24/7**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Arma tu bot con Builder Bot | Vende 24/7 en WhatsApp 2: Builder Bot | 45 | — | RAG 0.790 |
| 14 | Prueba tu bot en WhatsApp | Vende 24/7 en WhatsApp 6: Prueba en WhatsApp | 30 | — | RAG 0.414 |
| 15 | Agrega la plantilla de seguimiento | Vende 24/7 en WhatsApp 8: Plantilla de seguimiento | 30 | construye: Tu bot de WhatsApp (Automatización) | RAG 0.938 |
| 16 | Tu bot contestando tres preguntas reales | — (entrega) | 30 | construye: Tu bot contestando (Entrega) | entrega |

## Vender IA a clientes (`vender-ia`) · 555 min en total (9.2 h)


**Semana 1 · Las bases para venderle a otros**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 2 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | abre Biblioteca de prompts | fija |
| 3 | Arma tu primer COI | Prompting 3: Estructuras de prompting | 30 | abre COI; regalo; construye: Tu primer COI (COI) | fija |
| 4 | Tres tareas que podrías resolverle a un cliente | — (entrega) | 30 | construye: Tres tareas para un cliente (Entrega) | entrega |

**Semana 2 · Lo que Claude hace por tus clientes**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 5 | Crea un proyecto de Claude para un cliente | Claude 101 5: Instrucciones, projects y skills | 45 | construye: El proyecto de tu primer cliente (Proyecto) | a mano (en lugar de claude-101-03, el índice) |
| 6 | Mira lo que Claude puede hacer por tus clientes | Claude Chrome 4: Cosas que Claude hace por ti | 25 | — | RAG 0.976 |
| 7 | Investiga el negocio de un cliente con Claude | Claude Chrome 8: Claude investiga por ti | 30 | construye: La investigación de tu cliente (Texto) | RAG 0.607 |
| 8 | Una demostración de Claude lista para enseñar | — (entrega) | 30 | construye: Tu demostración de Claude (Entrega) | entrega |

**Semana 3 · Arma un bot de WhatsApp**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 9 | Arma tu bot con Builder Bot | Vende 24/7 en WhatsApp 2: Builder Bot | 45 | — | RAG 0.862 |
| 10 | Conecta tu bot con conectores y API | Vende 24/7 en WhatsApp 4: Builder Bot: conectores y API (4 y 5) | 45 | — | RAG 0.553 |
| 11 | Prueba tu bot en WhatsApp | Vende 24/7 en WhatsApp 6: Prueba en WhatsApp | 30 | construye: Tu bot de demostración (Automatización) | RAG 0.538 |
| 12 | Un bot de demostración para un cliente | — (entrega) | 30 | construye: Tu bot de demostración (Entrega) | entrega |

**Semana 4 · Instálalo y entrégalo**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 13 | Sube tu bot a un servidor en DigitalOcean | Vende 24/7 en WhatsApp 9: DigitalOcean | 45 | — | RAG 0.953 |
| 14 | Instala n8n en tu servidor | Vende 24/7 en WhatsApp 10: n8n | 40 | — | RAG 0.434 |
| 15 | Conecta n8n con tu bot | Vende 24/7 en WhatsApp 14: Conectar n8n | 45 | construye: Tu bot en un servidor (Automatización) | RAG 0.518 |
| 16 | Tu bot instalado y listo para entregar | — (entrega) | 30 | construye: Tu bot listo para entregar (Entrega) | entrega |

## Crear audiencia con IA (`audiencia`) · 525 min en total (8.8 h)


**Semana 1 · Las bases de la IA**

| # | Paso | Clase | Min | Extra | De dónde |
|---|---|---|---|---|---|
| 1 | Entiende cómo lee la IA lo que le pides | Flash Básico 4: Cómo entiende la IA | 25 | — | fija |
| 2 | Escribe tu primer prompt claro | Prompting 2: Prompting básico | 30 | abre Biblioteca de prompts | fija |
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
