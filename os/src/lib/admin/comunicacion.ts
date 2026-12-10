// Comunicación del panel (E4): los mensajes directos (secuencias) y las automatizaciones de StickyHive,
// en SOLO LECTURA. Lo devuelve server/panel_admin_api.py traduciendo lo de StickyHive en
// pipeline/comunicacion.py: el navegador nunca le habla a StickyHive.
import { PREFIJO } from './api';

export type TipoPaso = 'mensaje' | 'correo' | 'espera' | 'etiqueta' | 'condicion' | 'otro';

export interface Rama {
  /** «Si se cumple», «Si no se cumple», «Versión A»… */
  nombre: string;
  pasos: Paso[];
}

export interface Paso {
  tipo: TipoPaso;
  /** «Mensaje directo», «Le pone una etiqueta»… (o el nombre técnico si el servidor no lo conoce) */
  nombre: string;
  /** Cuánto espera antes de este paso («4 días»), o null si va de inmediato. */
  espera: string | null;
  /** El mensaje, el cuerpo del correo (ya como texto), la etiqueta, la condición o la espera. */
  texto: string | null;
  asunto: string | null;
  prendido: boolean;
  ramas: Rama[];
}

export interface Secuencia {
  id: string;
  nombre: string;
  descripcion: string | null;
  prendida: boolean;
  /** Cómo entra un miembro, ya en español: «Cuando recibe la etiqueta «Primeros Pasos».» */
  entrada: string;
  condiciones: string[];
  salida: string[];
  limite_diario: number | null;
  pasos_total: number | null;
  en_curso: number | null;
  actualizada: string | null;
}

export interface DetalleSecuencia extends Secuencia {
  pasos: Paso[];
  inscritos: { en_curso: number | null; pausados: number | null; terminaron: number | null; salieron: number | null; cancelados: number | null };
}

export interface Automatizacion {
  id: string;
  nombre: string;
  descripcion: string | null;
  prendida: boolean;
  disparador: string | null;
  acciones_total: number | null;
  limite_diario: number | null;
  ultima_corrida: string | null;
}

export interface DetalleAutomatizacion extends Automatizacion {
  cuando: string;
  /** Cuánto espera antes de volver a escribirle al mismo miembro («30 días»). */
  pausa_por_miembro: string | null;
  pasos: Paso[];
  corridas: { total: number | null; bien: number | null; fallaron: number | null; pendientes: number | null };
}

export interface Disparador {
  tipo: string;
  nombre: string;
  automatizaciones: Automatizacion[];
}

export interface ListaSecuencias {
  secuencias: Secuencia[];
}

export interface ListaAutomatizaciones {
  disparadores: Disparador[];
}

export type Cuadro = 'mensajes' | 'automatizaciones';

export const RUTA = `${PREFIJO}/comunicacion`;
export const rutaLista = (c: Cuadro) => `${RUTA}/${c}`;
export const rutaDetalle = (c: Cuadro, id: string) => `${RUTA}/${c}/${encodeURIComponent(id)}`;

// ─────────────────────────────────────────── las variables de StickyHive

/** Cómo se lee cada variable dentro de un mensaje. Las que no están aquí se enseñan tal cual. */
const VARIABLES: Record<string, string> = {
  'member.first_name': 'nombre',
  'member.name': 'nombre completo',
  'member.full_name': 'nombre completo',
  'member.last_name': 'apellido',
  'community.name': 'comunidad',
};

export type Trozo = { tipo: 'texto'; texto: string } | { tipo: 'variable'; texto: string; variable: string };

/** Parte un mensaje en texto y variables («{{member.first_name}}» → «nombre»). */
export function trozos(texto: string): Trozo[] {
  const out: Trozo[] = [];
  const re = /\{\{\s*([\w.]+)\s*\}\}/g;
  let i = 0;
  for (const m of texto.matchAll(re)) {
    const at = m.index ?? 0;
    if (at > i) out.push({ tipo: 'texto', texto: texto.slice(i, at) });
    const v = m[1] ?? '';
    out.push({ tipo: 'variable', variable: v, texto: VARIABLES[v] ?? v });
    i = at + m[0].length;
  }
  if (i < texto.length) out.push({ tipo: 'texto', texto: texto.slice(i) });
  return out;
}

// ─────────────────────────────────────────── resúmenes

const n = (x: number | null | undefined) => (typeof x === 'number' ? x : 0);

/** «3 pasos · 4 en curso · hasta 50 al día» */
export function resumenSecuencia(s: Secuencia): string {
  const partes: string[] = [];
  if (s.pasos_total != null) partes.push(`${s.pasos_total} ${s.pasos_total === 1 ? 'paso' : 'pasos'}`);
  partes.push(`${n(s.en_curso)} en curso`);
  if (s.limite_diario) partes.push(`entran hasta ${s.limite_diario} al día`);
  return partes.join(' · ');
}

/** Cuántas de las automatizaciones mostradas están prendidas. */
export function prendidas(d: Disparador[]): { prendidas: number; total: number } {
  const todas = d.flatMap((x) => x.automatizaciones);
  return { prendidas: todas.filter((a) => a.prendida).length, total: todas.length };
}
