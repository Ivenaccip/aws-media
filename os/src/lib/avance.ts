// OS·44 — la ficha y el avance del roadmap, guardados en el API (server/os_avance_api.py, back
// de Fase 1). Hasta aquí vivían solo en el navegador (state/store.tsx, localStorage).
//
//   GET /api/os/avance  → {avance | null, version, actualizado_en}
//   PUT /api/os/avance  {version, avance} → lo mismo, con la versión nueva
//   409 version_vieja   → {actual} (otro equipo guardó en medio)
//
// Viaja SOLO lo que la persona elige y lleva (CAMPOS de pipeline/dynamo/avance.py). Nombre,
// correo y plan no: vienen de otro lado. La ficha (sus 4 datos) se manda ya leída de lo que
// escribió, para que el panel no tenga que volver a leerla.
import { CAMINOS } from '../data/contenido';
import type { Estado } from '../state/store';
import { LLAVES, lee, type Llave } from './ficha';

export const RUTA = '/api/os/avance';

/** Topes del back (pipeline/dynamo/avance.py). */
export const MAX_TEXTO = 2000;
export const MAX_CORTO = 80;
export const MAX_FICHA = 300;
export const MAX_PARA = 8;
export const MAX_MARCAS = 60;
export const PASOS = 16;
const MARCA = /^[A-Za-z0-9_-]{1,40}$/;

export interface Avance {
  texto: string;
  para: string[];
  nivel: string;
  busca: string;
  camino: string;
  horas: number;
  armado: boolean;
  sencillo: boolean;
  hechos: number;
  misiones: Record<string, boolean>;
  cerrados: Record<string, boolean>;
  ficha: Partial<Record<Llave, string>>;
}

export interface Guardado {
  avance: Avance | null;
  version: number;
  actualizado_en: string | null;
  /** El plan del export de Skool (solo lectura). Sin el campo (un API viejo) no se toca el plan. */
  plan?: 'anual' | 'mensual' | null;
}

/** Los campos del store que viajan (sin la ficha, que se calcula). */
export const CAMPOS = ['texto', 'para', 'nivel', 'busca', 'camino', 'horas', 'armado', 'sencillo', 'hechos', 'misiones', 'cerrados'] as const;

const corta = (s: string, n: number): string => Array.from(s.trim()).slice(0, n).join('');

/**
 * Marca en `cerrados`: los pasos hechos cuentan en el roadmap aprobado (opción A, 23 dic 2026) y
 * no en la repostería de la muestra. Un avance sin ella empieza en 0 una sola vez (decisión del
 * dueño: «quien marcó pasos en la muestra empieza en 0»). Va en `cerrados` porque el back ya la
 * acepta ahí (pipeline/dynamo/avance.py) y se junta entre equipos como los demás avisos.
 */
export const SELLO = 'roadmap-a';

/** El avance con los pasos contados en el roadmap real: si no traía el sello, sus pasos van a 0. */
export function sella<T extends { hechos: number; cerrados: Record<string, boolean> }>(a: T): T {
  return a.cerrados[SELLO] === true ? a : { ...a, hechos: 0, cerrados: { ...a.cerrados, [SELLO]: true } };
}

function marcas(m: Record<string, boolean>): Record<string, boolean> {
  const fuera: Record<string, boolean> = {};
  // el sello primero: con el tope lleno, se queda él
  for (const k of Object.keys(m).sort((a, b) => Number(b === SELLO) - Number(a === SELLO) || (a < b ? -1 : a > b ? 1 : 0))) {
    if (m[k] && MARCA.test(k) && Object.keys(fuera).length < MAX_MARCAS) fuera[k] = true;
  }
  return fuera;
}

/** Lo que se sube: del estado, recortado a lo que el back acepta (un tope de más sería un 422). */
export function aAvance(e: Estado): Avance {
  const ficha: Partial<Record<Llave, string>> = {};
  const f = lee(e.texto).f;
  for (const k of LLAVES) {
    const v = corta(f[k] ?? '', MAX_FICHA);
    if (v) ficha[k] = v;
  }
  return {
    texto: corta(e.texto, MAX_TEXTO),
    para: [...new Set(e.para.map((p) => corta(p, MAX_CORTO)).filter(Boolean))].slice(0, MAX_PARA),
    nivel: corta(e.nivel, MAX_CORTO),
    busca: corta(e.busca, MAX_CORTO),
    camino: CAMINOS.some((c) => c.id === e.camino) ? e.camino : '',
    horas: Math.max(1, Math.min(12, Math.round(e.horas) || 1)),
    armado: e.armado,
    sencillo: e.sencillo,
    hechos: Math.max(0, Math.min(PASOS, Math.round(e.hechos) || 0)),
    misiones: marcas(e.misiones),
    cerrados: marcas(e.cerrados),
    ficha,
  };
}

/** Lo que se aplica al estado al leerlo. Un camino vacío no pisa el que ya hay. */
export function deAvance(a: Avance): Partial<Estado> {
  const p: Partial<Estado> = {
    texto: a.texto,
    para: [...a.para],
    nivel: a.nivel,
    busca: a.busca,
    horas: a.horas,
    armado: a.armado,
    sencillo: a.sencillo,
    hechos: a.hechos,
    misiones: { ...a.misiones },
    cerrados: { ...a.cerrados },
  };
  if (a.camino) p.camino = a.camino;
  return p;
}

/**
 * Junta dos avances sin perder progreso: lo elegido (texto, ficha, camino, horas…) sale de `base`;
 * las misiones y avisos cerrados, los de los dos. Los pasos hechos son los más, pero solo cuentan
 * los del mismo camino (cambiar de camino los vuelve a 0) y los del roadmap real (ver `SELLO`).
 *   - al abrir la sesión: base = lo guardado, otro = lo del navegador;
 *   - con un 409 al guardar: base = lo de este equipo (lo acaban de cambiar), otro = lo guardado.
 */
export function junta(base: Avance, otro: Avance): Avance {
  const b = sella(base);
  const o = sella(otro);
  const mismoCamino = !b.camino || !o.camino || b.camino === o.camino;
  return {
    ...b,
    armado: b.armado || o.armado,
    hechos: mismoCamino ? Math.max(b.hechos, o.hechos) : b.hechos,
    misiones: marcas({ ...o.misiones, ...b.misiones }),
    cerrados: marcas({ ...o.cerrados, ...b.cerrados }),
  };
}

/** Para comparar dos avances sin que importe el orden de las llaves. */
export function huella(a: Avance): string {
  const orden = (o: Record<string, unknown>) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]]));
  return JSON.stringify({ ...orden(a as unknown as Record<string, unknown>), misiones: orden(a.misiones), cerrados: orden(a.cerrados), ficha: orden(a.ficha) });
}

export type Respuesta =
  | { tipo: 'ok'; datos: Guardado }
  | { tipo: 'vieja'; actual: Guardado }
  | { tipo: 'sin_sesion' }
  | { tipo: 'sin_api' }
  | { tipo: 'error'; codigo: string; texto: string };

function detalle(cuerpo: unknown): Record<string, unknown> {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail;
    if (d && typeof d === 'object') return d as Record<string, unknown>;
  }
  return {};
}

/** Qué hacer con una respuesta del API. Puro, para probarlo sin red. */
export function interpretar(estado: number, cuerpo: unknown, esJson: boolean): Respuesta {
  if (!esJson) return { tipo: 'sin_api' };
  if (estado === 200) return { tipo: 'ok', datos: cuerpo as Guardado };
  if (estado === 401) return { tipo: 'sin_sesion' };
  const d = detalle(cuerpo);
  const codigo = typeof d.codigo === 'string' ? d.codigo : '';
  if (estado === 404 && !codigo) return { tipo: 'sin_api' };
  if (estado === 409 && codigo === 'version_vieja' && d.actual && typeof d.actual === 'object') {
    return { tipo: 'vieja', actual: d.actual as Guardado };
  }
  return {
    tipo: 'error',
    codigo: codigo || `http_${estado}`,
    texto: typeof d.texto === 'string' && d.texto ? d.texto : 'No pudimos guardar tu avance por ahora. Inténtalo en unos minutos.',
  };
}

async function llamar(init: RequestInit): Promise<Respuesta> {
  let r: Response;
  try {
    r = await fetch(RUTA, { credentials: 'same-origin', ...init, headers: { Accept: 'application/json', ...(init.headers ?? {}) } });
  } catch {
    return { tipo: 'error', codigo: 'sin_conexion', texto: 'Sin conexión: tu avance se guarda cuando vuelva.' };
  }
  const esJson = (r.headers.get('content-type') ?? '').includes('application/json');
  let datos: unknown = null;
  if (esJson) {
    try {
      datos = await r.json();
    } catch {
      datos = null;
    }
  }
  return interpretar(r.status, datos, esJson);
}

export const leerAvance = () => llamar({});
export const guardarAvance = (version: number, avance: Avance) =>
  llamar({ method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version, avance }) });
