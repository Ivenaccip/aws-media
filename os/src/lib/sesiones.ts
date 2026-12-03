// Próximas sesiones en vivo de la comunidad (calendario de muestra con la
// cadencia del prototipo: lunes y jueves Onboarding; martes, miércoles y
// viernes Creando Contigo; el día 15, Masterclass). Las reales saldrán del
// calendario de Skool (fase 1 · back). La liga de cada una es su página en
// Skool (EVENTO_URL en data/contenido.ts).
import { EVENTO_URL } from '../data/contenido';

export type TipoSesion = 'on' | 'cc' | 'mc';
export interface Sesion {
  fecha: Date;
  tipo: TipoSesion;
  t: string;
  l: string;
  url: string;
}

export const HORA = '6:00 p. m. CDMX';
export const HORA_OTRAS = '7:00 p. m. Bogotá y Quito';
export const HORA_LARGA = `${HORA} · ${HORA_OTRAS}`;
const DSEM = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];
const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
/** Días sin sesión (muestra: fiestas de fin de año). */
const SIN: readonly string[] = ['12-24', '12-25', '12-31', '1-1'];

export function sesionesDe(d: Date): Sesion[] {
  const clave = d.getMonth() + 1 + '-' + d.getDate();
  if (SIN.includes(clave)) return [];
  const de = (tipo: TipoSesion, t: string, l: string): Sesion[] => [{ fecha: d, tipo, t, l, url: EVENTO_URL[tipo] }];
  if (d.getDate() === 15) return de('mc', 'Masterclass', 'Masterclass: [tema]');
  const w = d.getDay();
  if (w === 1 || w === 4) return de('on', 'Onboarding', 'Onboarding: empieza aquí');
  if (w === 2 || w === 3 || w === 5) return de('cc', 'Creando Contigo', 'Creando Contigo: soporte a tus proyectos');
  return [];
}

export function proximas(n: number, hoy: Date = new Date()): Sesion[] {
  const r: Sesion[] = [];
  const d = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate());
  for (let i = 0; i < 30 && r.length < n; i++) {
    r.push(...sesionesDe(new Date(d)).slice(0, n - r.length));
    d.setDate(d.getDate() + 1);
  }
  return r;
}

const mismoDia = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** «Hoy», «Mañana» o «Jue 10 dic». */
export function cuando(s: Sesion, hoy: Date = new Date()): string {
  const man = new Date(hoy);
  man.setDate(hoy.getDate() + 1);
  if (mismoDia(s.fecha, hoy)) return 'Hoy';
  if (mismoDia(s.fecha, man)) return 'Mañana';
  return DSEM[s.fecha.getDay()] + ' ' + s.fecha.getDate() + ' ' + MES[s.fecha.getMonth()];
}
export const diaCorto = (s: Sesion) => ({ dia: DSEM[s.fecha.getDay()] ?? '', n: s.fecha.getDate() });
