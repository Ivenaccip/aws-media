// Contenido de muestra de la fase 1 (copiado del prototipo v4 y recortado con
// las decisiones del dueño, ver docs/os-v4/FASES.md). Todo lo que va entre
// corchetes — [DESCUENTO], [fecha], [Clase de COI]… — lo llena el dueño.
import type { LucideIcon } from 'lucide-react';
import {
  BookA, Bot, CalendarClock, Eye, FileText, Flame, GraduationCap, Library, MessageCircle, RefreshCw, Sparkles, TrendingUp, Video, Workflow,
} from 'lucide-react';

import { DICCIONARIO } from '../lib/diccionario';
import type { Ruta } from '../lib/router';
import caminosAula from './caminos.json';

export const SKOOL = 'https://www.skool.com/irremplazables';
export const CAL = 'https://www.skool.com/irremplazables/calendar';
/** Canal de WhatsApp de la comunidad (la liga la dio el dueño el 23 dic 2026). */
export const WHATSAPP = 'https://chat.whatsapp.com/CaEsCrYhpFF4TD92DLAPkK?s=cl&p=i&iam=2';
/** «Invita y gana»: en esta página de Skool cada quien ve su propio enlace de referidos. */
export const REFERIDOS = 'https://www.skool.com/settings?t=referrals';
/** Lo que gana quien invita (lo aclaró el dueño el 24 dic 2026): Inicio y el menú de tu cuenta dicen lo mismo. */
export const INVITA = 'Ganas el 50% de la mensualidad de cada persona que invites, mientras siga inscrita.';

/** Miembros de muestra para el buscador de «Entrar». */
export interface Miembro { n: string; desde: string; correo: string }
export const MIEMBROS: readonly Miembro[] = [
  { n: 'Mariana López', desde: 'abril de 2026', correo: 'ma••••@gmail.com' },
  { n: 'Mariano Ledesma', desde: 'agosto de 2026', correo: 'ma••••@hotmail.com' },
  { n: 'Marisol Vega', desde: 'octubre de 2026', correo: 'ma••••@outlook.com' },
  { n: 'Tomás Aguirre', desde: 'julio de 2026', correo: 'to••••@gmail.com' },
  { n: 'Camila Duarte', desde: 'mayo de 2026', correo: 'ca••••@gmail.com' },
];

// ── Caminos (paso 3 de la ficha) ──
// Cursos y temas de semana: de caminos.json (copia de media/library/aula/caminos.json, la misma
// que leerá la temporada del RAG; tests/test_caminos.py compara las dos). Decisión del dueño del
// 12 dic 2026. Aquí solo van los textos de pantalla, por id y en el mismo orden.
export type Semanas = readonly [string, string, string, string];
export interface Camino {
  /** El mismo id que en caminos.json: lo que debe guardar la ficha. */
  id: string;
  nm: string;
  corto: string;
  /** Qué perfil de persona es (la vista 1×4 lo dice). */
  perfil: string;
  /** Cursos del Aula de los que sale la temporada: Fundamentos primero. */
  cursos: readonly string[];
  desc: string;
  para: string;
  porque: string;
  entrega: string;
  /** Tema de cada semana (también es la consulta con la que la temporada busca clases). */
  sem: Semanas;
}
type TextoCamino = Omit<Camino, 'id' | 'nm' | 'cursos' | 'sem'>;
const TEXTOS: Readonly<Record<string, TextoCamino>> = {
  'desde-cero': {
    corto: 'Las bases de la IA y tu primera mejora real, sin tecnicismos.', perfil: 'Principiante con método',
    desc: 'Aprendes a darle contexto a la IA y la usas en algo de tu día a día desde la primera semana.',
    para: 'Quien empieza, o usa la IA a veces y quiere hacerlo con método.', porque: 'Parte de lo que ya sabes y te da una mejora real en la primera semana.',
    entrega: 'Tu primera skill de Claude, usada en una tarea real.',
  },
  'mi-negocio': {
    corto: 'Ahorra tiempo y quítate lo que se repite en tu operación.', perfil: 'Dueño(a) de negocio',
    desc: 'Encuentras qué se repite en tu negocio y lo conviertes en procesos que corren casi solos.',
    para: 'Quien ya tiene un negocio u operación y quiere ahorrar horas.', porque: 'Lleva la IA a tu operación: pedidos, mensajes y tareas que se repiten.',
    entrega: 'Una tarea de tu negocio que corre sola, con tres corridas reales.',
  },
  'vender-ia': {
    corto: 'Convierte lo que sabes en un servicio con IA que otros te pagan.', perfil: 'Freelancer o consultor(a)',
    desc: 'Aprendes lo que Claude puede hacer por tus clientes y les entregas un bot de WhatsApp funcionando.',
    para: 'Freelancers, consultores y agencias que quieren vender servicios con IA.', porque: 'Para convertir lo que sabes en un servicio que vendes con IA.',
    entrega: 'Un bot de WhatsApp funcionando para un cliente real.',
  },
  audiencia: {
    corto: 'Publica con constancia y haz crecer tu audiencia con ayuda de la IA.', perfil: 'Creador(a) o marca',
    desc: 'Creas imágenes y videos con IA y montas un ritmo de publicación que puedes sostener.',
    para: 'Creadores y marcas que quieren audiencia sin vivir pegados a las redes.', porque: 'Para publicar con constancia y ganar audiencia con ayuda de la IA.',
    entrega: 'Tus primeras piezas publicadas y tu primer reporte de resultados.',
  },
};

function cuatro(id: string, s: readonly string[]): Semanas {
  if (s.length !== 4) throw new Error(`caminos.json: «${id}» debe traer 4 semanas`);
  return [s[0]!, s[1]!, s[2]!, s[3]!];
}

export const CAMINOS: readonly Camino[] = caminosAula.caminos.map((c) => {
  const t = TEXTOS[c.id];
  if (!t) throw new Error(`caminos.json: falta el texto de pantalla de «${c.id}»`);
  return { id: c.id, nm: c.nombre, cursos: c.cursos, sem: cuatro(c.id, c.semanas), ...t };
});

// El estado guarda el ID del camino, no su lugar en la lista: si mañana se reordena
// caminos.json, nadie cambia de camino. Lo mismo debe guardar el back (OS·44).
export const CAMINO_INICIAL: string = CAMINOS[0]!.id;
/** Orden de la lista hasta el 12 dic 2026, cuando el estado guardaba el número. Fijo a
 *  propósito: traduce lo que ya está en el navegador aunque la lista cambie después. */
const ORDEN_CON_NUMERO = ['desde-cero', 'mi-negocio', 'vender-ia', 'audiencia'] as const;

/** El camino de un id. Un id que ya no existe cae en el primero. */
export function caminoDe(id: string): Camino {
  return CAMINOS.find((c) => c.id === id) ?? CAMINOS[0]!;
}

/** Lo que traiga el navegador, como id válido: un id que existe, o el número de antes. */
export function idCamino(v: unknown): string {
  if (typeof v === 'string' && CAMINOS.some((c) => c.id === v)) return v;
  if (typeof v === 'number') {
    const viejo = ORDEN_CON_NUMERO[v];
    if (viejo && CAMINOS.some((c) => c.id === viejo)) return viejo;
  }
  return CAMINO_INICIAL;
}

// ── Los 16 pasos de la temporada (MUESTRA: una repostería; solo en local y sin API) ──
// Los reales salen del API por camino (lib/roadmap.ts).
export interface Paso {
  s: 1 | 2 | 3 | 4;
  t: string;
  /** minutos */
  m: number;
  /** clase del Aula de Skool (el enlace llega del RAG) */
  c?: string;
  /** herramienta del OS que ayuda en el paso */
  h?: string;
  /** entrega de la semana */
  ent?: true;
  premio?: true;
  /** Lo que queda hecho al terminar el paso (sale en «Lo que has construido»). */
  obra?: { tipo: TipoObra; t: string };
}
export type TipoObra = 'COI' | 'Texto' | 'Proyecto' | 'Imagen' | 'Entrega' | 'Cotización' | 'Automatización';
export const PASOS: readonly Paso[] = [
  { s: 1, t: 'Arma tu primer COI', m: 20, c: '[Clase de COI]', h: 'COI', premio: true, obra: { tipo: 'COI', t: 'Tu primer COI' } },
  { s: 1, t: 'Anota lo que más te preguntan', m: 40, c: 'Responde a tus clientes el triple de rápido con Text Blaze', obra: { tipo: 'Texto', t: 'Tus respuestas a lo que más te preguntan' } },
  { s: 1, t: 'Enséñale tu menú y tus precios', m: 60, c: 'Claude 101: Instrucciones, Projects y Skills', obra: { tipo: 'Proyecto', t: 'Tu proyecto con tu menú y tus precios' } },
  { s: 1, t: 'Tu lista de lo que se repite', m: 30, ent: true, obra: { tipo: 'Entrega', t: 'Tu lista de lo que se repite' } },
  { s: 2, t: 'Crea la foto de tu pastel estrella', m: 30, c: 'Crea tu primera imagen con IA', obra: { tipo: 'Imagen', t: 'La foto de tu pastel estrella' } },
  { s: 2, t: 'Dicta diez textos para tus fotos', m: 45, c: 'Hablar es 4 veces más rápido que escribir: Wispr Flow', obra: { tipo: 'Texto', t: 'Diez textos para tus fotos' } },
  { s: 2, t: 'Adapta tu foto para historias', m: 30, c: 'Una foto, cada red: historias, reels y publicaciones', obra: { tipo: 'Imagen', t: 'Tu foto para historias' } },
  { s: 2, t: 'Tres publicaciones con tu producto', m: 40, ent: true, obra: { tipo: 'Entrega', t: 'Tres publicaciones con tu producto' } },
  { s: 3, t: 'Entiende el método antes de cotizar', m: 30, c: 'Por qué necesitas una metodología antes de usar IA' },
  { s: 3, t: 'Crea tu proyecto de cotización', m: 45, c: 'Metodología Maya Cero: descargar la plantilla y crear el proyecto', obra: { tipo: 'Proyecto', t: 'Tu proyecto de cotización' } },
  { s: 3, t: 'Genera tu primera cotización', m: 45, c: 'Comando «inicializa»: generar una propuesta comercial con IA', obra: { tipo: 'Cotización', t: 'Tu primera cotización' } },
  { s: 3, t: 'Tu cotización modelo', m: 30, ent: true, obra: { tipo: 'Entrega', t: 'Tu cotización modelo' } },
  { s: 4, t: 'Programa una tarea que se haga sola', m: 45, c: 'Tareas programadas en Claude in Chrome', obra: { tipo: 'Automatización', t: 'Una tarea que se hace sola' } },
  { s: 4, t: 'Enséñale a Claude cómo trabajas', m: 45, c: 'Enseña a Claude: graba tu flujo de trabajo para que lo replique', obra: { tipo: 'Proyecto', t: 'Tu forma de trabajar, grabada para Claude' } },
  { s: 4, t: 'Arma el aviso de pedido', m: 40, h: 'Constructor', obra: { tipo: 'Automatización', t: 'Tu aviso de pedido' } },
  { s: 4, t: 'Un aviso automático por pedido', m: 40, ent: true, obra: { tipo: 'Entrega', t: 'Tu aviso automático, con tres pedidos reales' } },
];

// ── Herramientas: Central, Marketing y Automatizaciones (sin créditos) ──
export type Categoria = 'Central' | 'Marketing' | 'Automatizaciones';
export const CATS: readonly Categoria[] = ['Central', 'Marketing', 'Automatizaciones'];
export interface Herramienta {
  cat: Categoria;
  t: string;
  ico: LucideIcon;
  d: string;
  /** nota al pie: «Con Blotato, aparte» */
  nota?: string;
  premio?: true;
  /** La pantalla que abre «Abrir». Sin ella, la herramienta dice «Próximamente» y no tiene botón. */
  abre?: Ruta;
  /** Una página del sitio que no pide cuenta, en otra pestaña: el diccionario siempre, y COI si no hay cuenta. */
  pagina?: string;
  /** Lo que dice en «Mis herramientas» de Inicio (más corto que `d`). */
  corta?: string;
}
export const HERR: readonly Herramienta[] = [
  { cat: 'Central', t: 'COI', ico: FileText, d: 'Diseña un prompt: Contexto, Objetivo e Instrucciones.', premio: true, abre: 'coi', pagina: '/coi', corta: 'Arma un prompt en segundos' },
  { cat: 'Central', t: 'Biblioteca de prompts', ico: Library, d: 'Prompts listos para copiar, usar y fijar.', abre: 'biblioteca', corta: 'Listos para copiar y usar' },
  { cat: 'Central', t: 'Pregúntale a la clase', ico: MessageCircle, d: 'Pregunta algo y te responde con la clase y el minuto. También vive en cada paso de tu roadmap.', abre: 'pregunta', corta: 'Te responde con la clase y el minuto' },
  { cat: 'Central', t: 'Diccionario de la IA', ico: BookA, d: 'Las palabras técnicas de las clases, en español sencillo y con un ejemplo.', pagina: DICCIONARIO, corta: 'Las palabras técnicas, fáciles' },
  { cat: 'Marketing', t: 'Agenda tus publicaciones', ico: CalendarClock, d: 'Programa tus posts en todas tus redes.', nota: 'Con Blotato, aparte' },
  { cat: 'Marketing', t: 'Investiga tu competencia', ico: Eye, d: 'Qué le está funcionando a quien vigilas.', nota: 'Con Blotato, aparte' },
  { cat: 'Marketing', t: 'Ver mis métricas', ico: TrendingUp, d: 'Cómo rinden tus publicaciones.', nota: 'Con Blotato, aparte' },
  { cat: 'Marketing', t: 'Publicaciones automáticas', ico: RefreshCw, d: 'Una publicación al día, sola, desde una foto tuya.', nota: 'Con Blotato, aparte' },
  { cat: 'Automatizaciones', t: 'Constructor', ico: Workflow, d: 'Arma tu flujo cuadro por cuadro y descárgalo para n8n.' },
  { cat: 'Automatizaciones', t: 'Asistente', ico: Sparkles, d: 'Cuéntanos qué quieres automatizar y te armamos el flujo.' },
];
export const ICONO_ASISTENTE = Bot;

// ── Beneficios: mensual vs. anual ──
// Los dio el dueño el 18 dic 2026: Hostinger y Blotato para todos los planes, el Club Anual solo
// para el anual. Hostinger VPS y Namecheap salieron (Namecheap vuelve cuando haya liga y código).
// Ojo: todo esto viaja en el JS de la página; el candado del anual es de pantalla, no un secreto.
export interface Beneficio {
  t: string;
  k: string;
  /** lo grande de la tarjeta: el descuento */
  m: string;
  d: string;
  /** «todos» = cualquier plan; «anual» = solo plan anual */
  tipo: 'todos' | 'anual';
  /** semana de la temporada que lo usa */
  sem?: number;
  /** enlace del socio (lo entrega el dueño) */
  url?: string;
  /** código que se pega en el sitio del socio */
  codigo?: string;
}
export const BEN: readonly Beneficio[] = [
  {
    t: 'Hostinger', k: 'Hosting', m: '10% de descuento', tipo: 'todos',
    d: 'Crea tu cuenta con Hostinger Horizons y pon en línea lo que construyas. Con 30 días de garantía.',
    url: 'https://www.hostinger.com/fundamentosai', codigo: 'FUNDAMENTOSAI',
  },
  {
    t: 'Blotato', k: 'Publicar', m: '50% de descuento', tipo: 'todos',
    d: 'Para programar tus publicaciones en todas tus redes.',
    url: 'https://tolt.link/irremplazables', codigo: 'IBYFAI50',
  },
  {
    t: 'Club Anual Irremplazable', k: 'Software', m: 'Catálogo completo', tipo: 'anual',
    d: 'El catálogo de herramientas del plan anual.',
    url: 'https://club.irremplazables.ai/es', codigo: 'IBYFAI',
  },
];
/** Textos del plan anual. Los precios los pone el dueño: vacíos, la pantalla no los muestra. */
export const OFERTA = { titulo: 'Ahorra 4 meses', precioAnual: '', precio12: '' };

// ── Recorrido (reducido a la columna izquierda) ──
/** Secciones de tu espacio. «Mi perfil» no va en el menú: se abre desde tu
 *  nombre (menú de la cuenta) y desde el botón de Inicio. */
export type Seccion = 'inicio' | 'perfil' | 'roadmap' | 'herramientas' | 'beneficios' | 'miembros';
export const NAV: readonly { id: Seccion; t: string; m: string; pronto?: true }[] = [
  { id: 'inicio', t: 'Inicio', m: 'Inicio' },
  { id: 'roadmap', t: 'Mi roadmap', m: 'Roadmap' },
  { id: 'herramientas', t: 'Herramientas', m: 'Herram.' },
  { id: 'beneficios', t: 'Beneficios', m: 'Benef.' },
  { id: 'miembros', t: 'Miembros', m: 'Miembros', pronto: true },
];
/** Paradas del recorrido, en orden. Empieza en Herramientas porque se llega
 *  desde el regalo: lo primero que ves es dónde quedó tu COI. */
export const TOUR: readonly { id: Seccion; t: string; d: string }[] = [
  { id: 'herramientas', t: 'Aquí está tu COI', d: 'Vive en Herramientas, dentro de Central. Ábrelo cada vez que le vayas a pedir algo a tu IA. Aquí también están Marketing y Automatizaciones.' },
  { id: 'inicio', t: 'Este es tu inicio', d: 'Aquí ves tu clase pendiente y los pasos de tu semana, tus herramientas, «Invita y gana» y el canal de WhatsApp. Tu perfil, con tu foto, se abre desde tu nombre.' },
  { id: 'roadmap', t: 'Aquí vive tu temporada', d: 'Tu camino de 4 semanas, paso por paso. Cada paso te dice qué clase del Aula de Skool ver.' },
  { id: 'beneficios', t: 'Aquí, tus beneficios', d: 'Descuentos para lo que construyes. Los que dicen «Plan anual» se abren con ese plan.' },
  { id: 'miembros', t: 'Próximamente, los miembros', d: 'Vas a encontrar a quien va en tu mismo camino para preguntarle cómo lo hizo. Lo estamos terminando.' },
];

// ── El rompecabezas ──
// Las 8 etapas (dos piezas cada una) y sus cuentas salen de screens/Rompecabezas.tsx, con el
// roadmap real del camino: aquí no va ningún número fijo.
export const VOZ: readonly string[] = [
  'Primero ordeno las piezas: tu ficha y tu camino.',
  'Empiezo por las esquinas: de dónde sales y a dónde vas.',
  'Ya están las esquinas. Ahora los bordes.',
  'Los bordes son las clases del Aula que te tocan.',
  'Arriba y abajo, listos. Faltan los lados.',
  'Ahora las entregas: lo que vas a tener hecho.',
  'Ya cerró el borde. Ahora el centro: tus pasos.',
  'Las últimas piezas: tus herramientas.',
  'Listo: tu rompecabezas ya es tu mapa.',
];
/** Orden en que la llama pone las 16 piezas: esquinas, bordes y centro. */
export const ORDEN_PIEZAS = [0, 3, 12, 15, 1, 2, 13, 14, 4, 8, 7, 11, 5, 6, 9, 10] as const;

// ── Medallas (MUESTRA: las de verdad las define el dueño) ──
// Apagadas desde el 24 dic 2026: se contaban con los pasos hechos, no con el uso real. Inicio ya no
// las muestra y Mi perfil dice «Próximamente». La lista queda para cuando cuenten el uso de verdad.
// Cada medalla sube de nivel con el uso: bronce → plata → oro → diamante. Para
// cambiarlas basta con esta lista (nombre, ícono, forma, unidad y los cuatro
// umbrales). Cuánto lleva cada persona sale de lib/medallas.ts.
export type Forma = 'circulo' | 'hexagono' | 'octagono' | 'escudo';
export interface Medalla {
  k: string;
  t: string;
  ico: LucideIcon;
  forma: Forma;
  /** Qué se cuenta: [singular, plural]. */
  u: readonly [string, string];
  /** Lo que hay que juntar para bronce, plata, oro y diamante. */
  niveles: readonly [number, number, number, number];
  /** Cómo se empieza (lo que se ve mientras está apagada). */
  como: string;
}
export const MEDALLAS: readonly Medalla[] = [
  { k: 'coi', t: 'COI', ico: FileText, forma: 'circulo', u: ['COI armado', 'COIs armados'], niveles: [1, 5, 15, 40], como: 'Arma tu primer COI' },
  { k: 'prompts', t: 'Prompts', ico: Library, forma: 'hexagono', u: ['prompt guardado', 'prompts guardados'], niveles: [3, 10, 25, 60], como: 'Guarda 3 prompts en tu biblioteca' },
  { k: 'envivo', t: 'En vivo', ico: Video, forma: 'escudo', u: ['sesión en vivo', 'sesiones en vivo'], niveles: [1, 3, 8, 20], como: 'Entra a una sesión en vivo' },
  { k: 'constancia', t: 'Constancia', ico: Flame, forma: 'circulo', u: ['semana seguida', 'semanas seguidas'], niveles: [1, 2, 4, 8], como: 'Avanza una semana completa' },
  // Diamante = el certificado: terminar el curso (20 lecciones de muestra).
  { k: 'fundamentos', t: 'Certificado Fundamentos IA', ico: GraduationCap, forma: 'hexagono', u: ['lección completada', 'lecciones completadas'], niveles: [1, 5, 10, 20], como: 'Empieza el curso Fundamentos IA' },
];
