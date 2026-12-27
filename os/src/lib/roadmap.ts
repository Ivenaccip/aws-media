// «Mi roadmap» (opción A, aprobada por el dueño el 23 dic 2026): un roadmap revisado por camino,
// el mismo para todos los del camino. Sale del API (back de Fase 1, que lo lee de
// media/library/aula/roadmaps.json y le pone a cada clase su liga y su título desde la tabla de
// clases). Aquí no vive ningún roadmap real: el navegador no inventa clases ni ligas.
//
//   GET /api/os/roadmap/{camino} → {camino, version, pasos: [16 × paso]}
//     paso = {s, t, m, leccion?, h?, ent?, premio?, obra?: {tipo, t},
//             clase: {leccion_id, titulo, curso, url | null, inicio_s, palabras} | null}
//     (back: server/os_roadmap_api.py y pipeline/aula_roadmaps.py de Fase 1)
//   401 (por el estado, sin mirar el cuerpo) · 404 {codigo} camino que no existe · 503 no_disponible
//
// Solo en local y sin API (modo «muestra») salen los 16 pasos de la repostería de contenido.ts.
// Fuera de local nunca: si el API no responde, la pantalla lo dice y ofrece intentar otra vez.
import { useCallback, useEffect, useState } from 'react';

import { HERR, PASOS as MUESTRA, type TipoObra } from '../data/contenido';
import { palabrasDe, type Palabra } from './diccionario';
import { ligaSegura } from './pregunta';
import { modo, refrescar, type Modo } from './sesion';

export const RUTA = '/api/os/roadmap';
export const PASOS = 16;
export const SEMANAS = 4;
export const POR_SEMANA = PASOS / SEMANAS;

const TIPOS: readonly TipoObra[] = ['COI', 'Texto', 'Proyecto', 'Imagen', 'Entrega', 'Cotización', 'Automatización'];

/** Un paso como lo pinta la pantalla, venga del API o de la muestra. */
export interface PasoVista {
  /** Semana: 1 a 4. */
  s: number;
  t: string;
  /** Minutos (un estimado). */
  m: number;
  /** Herramienta del OS que abre el paso (`t` de HERR). */
  h?: string;
  /** Entrega de la semana: como máximo una, al final. */
  ent?: boolean;
  /** El regalo (el COI), en el primer paso con COI. */
  premio?: boolean;
  /** Lo que suma a «Lo que has construido». */
  obra?: { tipo: TipoObra; t: string };
  /** «Flash Básico · IA generativa». Sin clase (una tarea o la entrega), no viene. */
  clase?: string;
  /** La liga de la clase, solo si se puede abrir (http/https y no de relleno). */
  liga?: string;
  /** Palabras del diccionario que se explican en la clase. */
  palabras?: readonly Palabra[];
}

/** Espacio que no corta renglón: cada parte de la etiqueta se queda junta («pasos 13 al 16»). */
const NB = '\u00a0';

/** «Semana 2 · pasos 5 al 8»: las semanas van sin fechas (decisión del dueño, 23 dic). Si no cabe en
 *  un renglón, solo se corta junto a «·». */
export const pasosDeSemana = (w: number): string => `pasos${NB}${(w - 1) * POR_SEMANA + 1}${NB}al${NB}${w * POR_SEMANA}`;
export const semanaTxt = (w: number): string => `Semana${NB}${w} · ${pasosDeSemana(w)}`;

/**
 * Elegir camino: en otro camino los pasos hechos vuelven a 0 (decisión del dueño, 23 dic); si en
 * la misma visita vuelve al camino de antes, recupera los suyos.
 */
export const eligeCamino = (antes: { camino: string; hechos: number }, id: string): { camino: string; hechos: number } => ({
  camino: id,
  hechos: id === antes.camino ? antes.hechos : 0,
});

/** Minutos de toda la temporada. */
export const minutosDe = (pasos: readonly PasoVista[]): number => pasos.reduce((a, p) => a + p.m, 0);

/**
 * Las 8 etapas del rompecabezas (dos piezas cada una) con las cuentas del roadmap real del camino.
 * Sin roadmap todavía (cargando o con error) van sin cuenta: ningún número es fijo ni inventado.
 */
export function etapasArmado(pasos: readonly PasoVista[] | null, nombreCamino: string): (readonly [string, string])[] {
  const cuenta = (n: number, uno: string, varios: string): string => (pasos ? `${n}${NB}${n === 1 ? uno : varios}` : '');
  const cuantos = (f: (p: PasoVista) => boolean): number => (pasos ? pasos.filter(f).length : 0);
  const herr = new Set((pasos ?? []).flatMap((p) => (p.h ? [p.h] : []))).size;
  const horas = Math.max(1, Math.round(minutosDe(pasos ?? []) / 60));
  return [
    ['Leí tu ficha', 'tus respuestas'],
    ['Tomé el camino que elegiste', nombreCamino],
    ['Traje las clases de tu camino', cuenta(cuantos((p) => !!p.clase), 'clase', 'clases')],
    ['Acomodé tus 4 semanas', cuenta(pasos?.length ?? 0, 'paso', 'pasos')],
    ['Puse tus entregas', cuenta(cuantos((p) => !!p.ent), 'entrega', 'entregas')],
    ['Marqué tus herramientas', cuenta(herr, 'herramienta', 'herramientas')],
    ['Sumé el tiempo de cada paso', pasos ? `unas${NB}${horas}${NB}${horas === 1 ? 'hora' : 'horas'}` : ''],
    ['Desbloqueé tu primera herramienta', 'COI'],
  ];
}

const texto = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');

/** Lo que dice un paso de clase cuando el servidor todavía no trae su título (sin «Ver clase»). */
export const CLASE_SIN_DATOS = 'Clase del Aula';

/** Una clase del API → «Curso · Título» y su liga (si es abrible). */
function deClase(v: unknown): Pick<PasoVista, 'clase' | 'liga' | 'palabras'> {
  if (!v || typeof v !== 'object') return {};
  const c = v as Record<string, unknown>;
  const titulo = texto(c.titulo);
  const curso = texto(c.curso);
  const clase = [curso, titulo].filter(Boolean).join(' · ');
  const liga = ligaSegura(typeof c.url === 'string' ? c.url : null);
  const palabras = palabrasDe(c.palabras);
  return { ...(clase ? { clase } : {}), ...(liga ? { liga } : {}), ...(palabras.length ? { palabras } : {}) };
}

/**
 * Los pasos que mandó el API, revisados. null si no tienen la forma del contrato: 16 pasos,
 * 4 por semana y en orden, cada uno con título y minutos. Lo que sobra o no se conoce (una
 * herramienta o un tipo de obra que el OS no tiene) se quita en lugar de romper la pantalla.
 */
export function aPasos(cuerpo: unknown, camino: string): PasoVista[] | null {
  if (!cuerpo || typeof cuerpo !== 'object') return null;
  const r = cuerpo as Record<string, unknown>;
  if (r.camino !== camino || !Array.isArray(r.pasos) || r.pasos.length !== PASOS) return null;
  const pasos: PasoVista[] = [];
  for (const [j, v] of r.pasos.entries()) {
    if (!v || typeof v !== 'object') return null;
    const p = v as Record<string, unknown>;
    const t = texto(p.t);
    const m = typeof p.m === 'number' && Number.isFinite(p.m) && p.m > 0 ? Math.round(p.m) : 0;
    if (p.s !== Math.floor(j / POR_SEMANA) + 1 || !t || !m) return null;
    const paso: PasoVista = { s: p.s, t, m, ...deClase(p.clase) };
    // el paso es de una clase que la tabla todavía no tiene (`leccion` sin `clase`): no es una tarea
    if (!paso.clase && texto(p.leccion)) paso.clase = CLASE_SIN_DATOS;
    const h = texto(p.h);
    if (h && HERR.some((x) => x.t === h)) paso.h = h;
    if (p.ent === true) paso.ent = true;
    if (p.premio === true) paso.premio = true;
    const o = p.obra && typeof p.obra === 'object' ? (p.obra as Record<string, unknown>) : null;
    const ot = o ? texto(o.t) : '';
    if (o && ot && TIPOS.includes(o.tipo as TipoObra)) paso.obra = { tipo: o.tipo as TipoObra, t: ot };
    pasos.push(paso);
  }
  return pasos;
}

/** La repostería de muestra con la misma forma (solo en local, sin API). Sin ligas: no hay clases. */
export const PASOS_MUESTRA: readonly PasoVista[] = MUESTRA.map(({ c, ...p }) => ({ ...p, ...(c ? { clase: c } : {}) }));

export type Leido =
  | { tipo: 'ok'; pasos: PasoVista[] }
  /** `sin_sesion`: la sesión venció y no se pudo renovar. */
  | { tipo: 'error'; codigo: string; texto: string };

export const NO_RESPONDE = 'No pudimos traer tu roadmap. Inténtalo en unos minutos; si sigue igual, avísanos en Skool.';
export const VENCIDA = 'Tu sesión venció. Entra otra vez: tu avance quedó guardado.';
const INCOMPLETO = 'Tu roadmap llegó incompleto. Inténtalo otra vez; si sigue igual, avísanos en Skool.';

function detalle(cuerpo: unknown): Record<string, unknown> {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail;
    if (d && typeof d === 'object') return d as Record<string, unknown>;
  }
  return {};
}

/** Qué hacer con una respuesta del API. Puro, para probarlo sin red. El 401 se ve por el estado. */
export function interpretar(estado: number, cuerpo: unknown, esJson: boolean, camino: string): Leido | 'sin_sesion' {
  if (estado === 401) return 'sin_sesion';
  if (!esJson) return { tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE };
  if (estado === 200) {
    const pasos = aPasos(cuerpo, camino);
    return pasos ? { tipo: 'ok', pasos } : { tipo: 'error', codigo: 'roadmap_incompleto', texto: INCOMPLETO };
  }
  const d = detalle(cuerpo);
  const codigo = typeof d.codigo === 'string' && d.codigo ? d.codigo : estado === 404 ? 'sin_api' : `http_${estado}`;
  return { tipo: 'error', codigo, texto: typeof d.texto === 'string' && d.texto ? d.texto : NO_RESPONDE };
}

async function pedir(camino: string): Promise<Leido | 'sin_sesion'> {
  let r: Response;
  try {
    r = await fetch(`${RUTA}/${encodeURIComponent(camino)}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
  } catch {
    return { tipo: 'error', codigo: 'sin_conexion', texto: 'Sin conexión. Revisa tu internet e inténtalo otra vez.' };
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
  return interpretar(r.status, datos, esJson, camino);
}

/** Trae el roadmap de un camino. Un 401 renueva el token una vez y vuelve a pedirlo. */
export async function leerRoadmap(camino: string): Promise<Leido> {
  const r = await pedir(camino);
  if (r !== 'sin_sesion') return r;
  const otra = (await refrescar()) ? await pedir(camino) : 'sin_sesion';
  return otra === 'sin_sesion' ? { tipo: 'error', codigo: 'sin_sesion', texto: VENCIDA } : otra;
}

// ── El hook de las pantallas ──

export type VistaRoadmap =
  | { tipo: 'cargando' }
  | { tipo: 'listo'; pasos: readonly PasoVista[]; muestra: boolean }
  | { tipo: 'error'; codigo: string; texto: string };

/** El roadmap es el mismo para todos los del camino: se pide una vez por camino y carga de página. */
const listos = new Map<string, VistaRoadmap>();
const enVuelo = new Map<string, Promise<VistaRoadmap>>();
let modoSabido: Modo | null = null;

const MUESTRA_LISTA: VistaRoadmap = { tipo: 'listo', pasos: PASOS_MUESTRA, muestra: true };

async function cargar(camino: string): Promise<VistaRoadmap> {
  const m = await modo();
  modoSabido = m;
  if (m === 'muestra') return MUESTRA_LISTA;
  if (m === 'caido') return { tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE };
  const ya = listos.get(camino);
  if (ya) return ya;
  let p = enVuelo.get(camino);
  if (!p) {
    p = leerRoadmap(camino).then((r): VistaRoadmap => {
      enVuelo.delete(camino);
      if (r.tipo !== 'ok') return r;
      const v: VistaRoadmap = { tipo: 'listo', pasos: r.pasos, muestra: false };
      listos.set(camino, v);
      return v;
    });
    enVuelo.set(camino, p);
  }
  return p;
}

const alArrancar = (camino: string): VistaRoadmap =>
  modoSabido === 'muestra' ? MUESTRA_LISTA : modoSabido === 'real' ? listos.get(camino) ?? { tipo: 'cargando' } : { tipo: 'cargando' };

/** Los pasos del camino. `otraVez` vuelve a pedirlos tras un error. */
export function useRoadmap(camino: string): { r: VistaRoadmap; otraVez: () => void } {
  const [r, setR] = useState<VistaRoadmap>(() => alArrancar(camino));
  const [vuelta, setVuelta] = useState(0);
  useEffect(() => {
    let vivo = true;
    setR(alArrancar(camino));
    void cargar(camino).then((v) => {
      if (vivo) setR(v);
    });
    return () => {
      vivo = false;
    };
  }, [camino, vuelta]);
  const otraVez = useCallback(() => {
    setR({ tipo: 'cargando' });
    setVuelta((x) => x + 1);
  }, []);
  return { r, otraVez };
}

/** Solo para las pruebas: olvida lo que ya se trajo. */
export function olvidar(): void {
  listos.clear();
  enVuelo.clear();
  modoSabido = null;
}
