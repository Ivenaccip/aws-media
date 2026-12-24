// El conteo de la votación del nombre de la llama para el panel (GET /api/admin/llama, lo sirve Fase 1):
//   {abierta, cierra, total, vistos, conteo: {lama, lami, otro}, propuestas: [{nombre, votos}]}
// Las propuestas las escribe la gente: se enseñan como texto, nunca como HTML.

export const RUTA_ADMIN_LLAMA = '/api/admin/llama';

export interface Propuesta {
  nombre: string;
  votos: number;
}

export interface ConteoLlama {
  abierta: boolean;
  cierra: string;
  total: number;
  vistos: number;
  conteo: { lama: number; lami: number; otro: number };
  propuestas: Propuesta[];
}

const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0);

/** El conteo del servidor, o null si no trae la forma. Las propuestas, de más a menos votos. */
export function aConteo(v: unknown): ConteoLlama | null {
  if (!v || typeof v !== 'object') return null;
  const o = v as Record<string, unknown>;
  if (typeof o.abierta !== 'boolean' || !o.conteo || typeof o.conteo !== 'object') return null;
  const c = o.conteo as Record<string, unknown>;
  const propuestas = (Array.isArray(o.propuestas) ? o.propuestas : [])
    .filter((p): p is Record<string, unknown> => !!p && typeof p === 'object' && typeof (p as Record<string, unknown>).nombre === 'string')
    .map((p) => ({ nombre: String(p.nombre), votos: num(p.votos) }))
    .sort((a, b) => b.votos - a.votos || a.nombre.localeCompare(b.nombre, 'es'));
  return {
    abierta: o.abierta,
    cierra: typeof o.cierra === 'string' ? o.cierra : '',
    total: num(o.total),
    vistos: num(o.vistos),
    conteo: { lama: num(c.lama), lami: num(c.lami), otro: num(c.otro) },
    propuestas,
  };
}

/** «12 %» de quienes vieron la ventana votaron. Vacío si nadie la ha visto. */
export function participacion(c: Pick<ConteoLlama, 'total' | 'vistos'>): string {
  if (!c.vistos) return '';
  return `${Math.round((Math.min(c.total, c.vistos) / c.vistos) * 100)} %`;
}

/** Solo en local y sin API (Vite solo): una muestra para ver la pantalla. */
export const muestraConteo = (): ConteoLlama => ({
  abierta: true,
  cierra: '2027-01-15',
  total: 9,
  vistos: 14,
  conteo: { lama: 4, lami: 3, otro: 2 },
  propuestas: [
    { nombre: 'Pelusa', votos: 1 },
    { nombre: 'Nube', votos: 1 },
  ],
});
