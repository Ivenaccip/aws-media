// Medallas de Mi perfil: cada una sube de nivel con el uso (bronce → plata →
// oro → diamante). Los umbrales viven en MEDALLAS (data/contenido.ts); aquí,
// la cuenta de en qué nivel va cada quien y cuánto le falta para el siguiente.
import { MEDALLAS, type Medalla } from '../data/contenido';
import type { Estado } from '../state/store';

export const NIVELES = ['Bronce', 'Plata', 'Oro', 'Diamante'] as const;
/** 0 = todavía apagada; 1 bronce, 2 plata, 3 oro, 4 diamante. */
export type Nivel = 0 | 1 | 2 | 3 | 4;

export interface Avance {
  m: Medalla;
  /** Cuánto lleva. */
  n: number;
  nivel: Nivel;
  /** Lo que pide el siguiente nivel; null si ya es diamante. */
  meta: number | null;
  /** Lo que le falta para el siguiente nivel (0 en diamante). */
  falta: number;
  /** 0..1 dentro del tramo hacia el siguiente nivel (1 en diamante). */
  pct: number;
}

export function nivelDe(n: number, niveles: readonly number[]): Nivel {
  return niveles.filter((u) => n >= u).length as Nivel;
}

export function avance(m: Medalla, n: number): Avance {
  const nivel = nivelDe(n, m.niveles);
  if (nivel === 4) return { m, n, nivel, meta: null, falta: 0, pct: 1 };
  const meta = m.niveles[nivel]!;
  const desde = nivel === 0 ? 0 : m.niveles[nivel - 1]!;
  return { m, n, nivel, meta, falta: meta - n, pct: Math.max(0, Math.min(1, (n - desde) / (meta - desde))) };
}

/** «Te faltan 4 COIs armados para plata» · «Nivel máximo» · cómo se empieza. */
export function faltaTxt(a: Avance): string {
  if (a.nivel === 4) return 'Nivel máximo: diamante';
  if (a.nivel === 0 && a.n === 0) return a.m.como;
  const [uno, varios] = a.m.u;
  return `Te ${a.falta === 1 ? 'falta' : 'faltan'} ${a.falta} ${a.falta === 1 ? uno : varios} para ${NIVELES[a.nivel]!.toLowerCase()}`;
}

/**
 * Cuánto lleva la persona en cada medalla. MUESTRA: sale del avance de su
 * temporada para que las pantallas se vean vivas. Con el back, cada número
 * vendrá de su uso real (COIs armados, prompts guardados, lecciones…).
 */
export function cuentas(e: Estado): Record<string, number> {
  const h = e.armado ? Math.min(16, e.hechos) : 0;
  return {
    coi: h >= 1 ? 1 + Math.floor(h / 3) : 0,
    prompts: h >= 3 ? 4 * h - 4 : 0, // al cerrar la temporada (16) llega a diamante
    imagen: h >= 7 ? h - 3 : h >= 5 ? 1 : 0,
    envivo: h >= 14 ? 3 : e.misiones.sesion || h >= 6 ? 1 : 0,
    constancia: e.caso === 'enfria' ? 0 : Math.floor(h / 4),
    fundamentos: h >= 4 ? Math.floor(h / 4) : 0,
  };
}

export function medallas(e: Estado): Avance[] {
  const c = cuentas(e);
  return MEDALLAS.map((m) => avance(m, c[m.k] ?? 0));
}

/** La que está más cerca de subir de nivel (para animar a seguir). */
export function masCerca(av: readonly Avance[]): Avance | undefined {
  const abiertas = av.filter((a) => a.nivel < 4);
  return [...abiertas].sort((a, b) => b.pct - a.pct || a.falta - b.falta)[0];
}
