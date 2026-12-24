// «Preguntas a la clase» para el panel (24 dic 2026, lo pidió el dueño vía «Prod MAIN 2»). SOLO LECTURA.
// Lee GET /api/admin/preguntas (lo sirve Fase 1):
//   {total, por_cobertura, por_clase: [{leccion_id, titulo, veces}],
//    preguntas: [{texto, dia, cobertura, clases}], siguiente}
// Contrato que confirmó Fase 1 (24 dic 2026): filtro `?cobertura=alta|parcial|ninguna`; página siguiente
// `?desde=<siguiente>` (cursor opaco, null al final; 50 por página, de la más nueva a la más vieja).
// `por_cobertura` trae siempre las 3 llaves, de los últimos 30 días y SIN el filtro; `total` y `por_clase`
// SÍ respetan el filtro. Las preguntas fuera de tema no se guardan. Errores: 403 `no_admin`,
// 503 `no_nube`/`no_disponible`, 422 `desde_invalido`/`cobertura_invalida`.
// Las preguntas las escribe la gente (sin su nombre): se enseñan como texto, nunca como HTML.
// Lo que más le sirve al dueño son las que las clases no contestan: van primero.

export const RUTA_ADMIN_PREGUNTAS = '/api/admin/preguntas';

export type Cobertura = 'alta' | 'parcial' | 'ninguna';
/** El filtro de la lista. `todas` no manda filtro al servidor. */
export type Filtro = Cobertura | 'todas';

export interface PorClase {
  leccion_id: string;
  titulo: string;
  veces: number;
}

export interface PreguntaAdmin {
  texto: string;
  /** Tal como lo manda el servidor (p. ej. «2026-12-24»); la pantalla lo pone bonito con `diaTxt`. */
  dia: string;
  /** alta · parcial · ninguna; otro valor del servidor se enseña tal cual. */
  cobertura: string;
  /** Los títulos de las clases que salieron como fuente. */
  clases: string[];
}

export interface PreguntasAdmin {
  /** Cuántas hay CON el filtro puesto. */
  total: number;
  /** Últimos 30 días, SIN el filtro. null si el servidor no lo manda: no se calcula con lo que llegó (sería solo una página). */
  por_cobertura: Record<Cobertura, number> | null;
  /** De las preguntas CON el filtro puesto. */
  por_clase: PorClase[];
  preguntas: PreguntaAdmin[];
  /** Para «Ver más»; null si ya no hay más. */
  siguiente: string | null;
}

/** De la que más le sirve al dueño (las clases no la contestan) a la que menos. */
export const ORDEN: readonly Cobertura[] = ['ninguna', 'parcial', 'alta'];

export const NOMBRE: Record<Cobertura, string> = {
  ninguna: 'No vienen en las clases',
  parcial: 'Las clases lo explican en parte',
  alta: 'Las clases lo explican',
};

/** Todas las de los últimos 30 días (sin filtro), o null si el servidor no manda `por_cobertura`. */
export const sumaCobertura = (pc: Record<Cobertura, number> | null): number | null =>
  pc ? ORDEN.reduce((s, c) => s + pc[c], 0) : null;

const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0);
const txt = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');
const esObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);

/** Una clase de la lista `clases`: un título, o {leccion_id, titulo}. */
function claseTxt(c: unknown): string {
  if (typeof c === 'string') return c.trim();
  if (esObj(c)) return txt(c.titulo) || txt(c.leccion_id);
  return '';
}

/** Lo que manda el servidor, revisado; null si no trae la forma (sin la lista de preguntas). */
export function aPreguntas(v: unknown): PreguntasAdmin | null {
  if (!esObj(v) || !Array.isArray(v.preguntas)) return null;
  const preguntas: PreguntaAdmin[] = [];
  for (const p of v.preguntas) {
    if (!esObj(p)) continue;
    const texto = txt(p.texto);
    if (!texto) continue;
    preguntas.push({
      texto,
      dia: txt(p.dia),
      cobertura: txt(p.cobertura),
      clases: (Array.isArray(p.clases) ? p.clases : []).map(claseTxt).filter(Boolean),
    });
  }
  const pc = v.por_cobertura;
  const por_clase = (Array.isArray(v.por_clase) ? v.por_clase : [])
    .filter(esObj)
    .map((c) => ({ leccion_id: txt(c.leccion_id), titulo: txt(c.titulo) || txt(c.leccion_id), veces: num(c.veces) }))
    .filter((c) => c.titulo)
    .sort((a, b) => b.veces - a.veces || a.titulo.localeCompare(b.titulo, 'es'));
  const sig = v.siguiente;
  return {
    total: num(v.total),
    por_cobertura: esObj(pc) ? { alta: num(pc.alta), parcial: num(pc.parcial), ninguna: num(pc.ninguna) } : null,
    por_clase,
    preguntas,
    siguiente: typeof sig === 'string' && sig.trim() ? sig.trim() : typeof sig === 'number' ? String(sig) : null,
  };
}

/**
 * La ruta de una página: el filtro va en `?cobertura=` y la página siguiente en `?desde=` (el `siguiente`
 * que mandó el servidor). Si el servidor manda en `siguiente` la ruta completa del panel, se usa tal cual.
 */
export function rutaPreguntas(filtro: Filtro, siguiente: string | null = null): string {
  if (siguiente && siguiente.startsWith(`${RUTA_ADMIN_PREGUNTAS}?`)) return siguiente;
  const q = new URLSearchParams();
  if (filtro !== 'todas') q.set('cobertura', filtro);
  if (siguiente) q.set('desde', siguiente);
  const s = q.toString();
  return s ? `${RUTA_ADMIN_PREGUNTAS}?${s}` : RUTA_ADMIN_PREGUNTAS;
}

/** Con un filtro puesto, solo esas (por si el servidor no filtra). */
export const filtrar = (ps: readonly PreguntaAdmin[], filtro: Filtro): PreguntaAdmin[] =>
  filtro === 'todas' ? [...ps] : ps.filter((p) => p.cobertura === filtro);

const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

/** «2026-12-24» (o un ISO con hora) → «24 dic 2026». Otro formato se deja como vino. */
export function diaTxt(dia: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(dia);
  if (!m) return dia;
  const mes = MESES[Number(m[2]) - 1];
  return mes ? `${Number(m[3])} ${mes} ${m[1]}` : dia;
}

export const nombreCobertura = (c: string): string => (c in NOMBRE ? NOMBRE[c as Cobertura] : c || 'Sin dato');

/** Solo en local y sin API (Vite solo): dos páginas de muestra para ver la pantalla y «Ver más». */
export function muestraPreguntas(filtro: Filtro, siguiente: string | null): PreguntasAdmin {
  const todas: PreguntaAdmin[] = [
    { texto: 'Pregunta de muestra: ¿cómo conecto mi CRM con un agente?', dia: '2026-12-24', cobertura: 'ninguna', clases: [] },
    { texto: 'Pregunta de muestra: ¿por qué la IA olvida lo que le dije en un chat largo?', dia: '2026-12-24', cobertura: 'alta', clases: ['La ventana de contexto'] },
    { texto: 'Pregunta de muestra: ¿cómo programo una tarea diaria con Claude?', dia: '2026-12-23', cobertura: 'parcial', clases: ['Tareas programadas'] },
    { texto: 'Pregunta de muestra: ¿cuánto cobra un bot de WhatsApp?', dia: '2026-12-23', cobertura: 'ninguna', clases: [] },
    { texto: 'Pregunta de muestra: ¿qué es un prompt de sistema?', dia: '2026-12-22', cobertura: 'alta', clases: ['Role prompting', 'Estructuras de prompting'] },
    { texto: 'Pregunta de muestra: ¿cómo facturo mis servicios de IA?', dia: '2026-12-22', cobertura: 'ninguna', clases: [] },
  ];
  const lista = filtrar(todas, filtro);
  const primera = !siguiente;
  const clases = new Set(lista.flatMap((p) => p.clases));
  // como el servidor: `total` y `por_clase` con el filtro, `por_cobertura` sin él
  return {
    total: lista.length,
    por_cobertura: { ninguna: 3, parcial: 1, alta: 2 },
    por_clase: [
      { leccion_id: 'contexto-02', titulo: 'La ventana de contexto', veces: 1 },
      { leccion_id: 'prompting-04', titulo: 'Role prompting', veces: 1 },
      { leccion_id: 'prompting-03', titulo: 'Estructuras de prompting', veces: 1 },
      { leccion_id: 'auto-07', titulo: 'Tareas programadas', veces: 1 },
    ].filter((c) => clases.has(c.titulo)),
    preguntas: primera ? lista.slice(0, 2) : lista.slice(2),
    siguiente: primera && lista.length > 2 ? 'muestra-2' : null,
  };
}
