// Próximas sesiones en vivo: el calendario REAL de Skool. Lo trae el API por StickyHive
// (server/os_sesiones_api.py, GET /api/os/sesiones) y lo guarda 3 días; aquí solo se lee y se
// pone en la hora de CDMX y en la de Bogotá y Quito. Antes era un calendario de muestra; lo
// cambió el dueño el 18 dic 2026 porque no coincidía con Skool.
//
// Si el API no contesta (sin sesión, sin StickyHive, sin calendario), no hay sesión: el aviso no
// sale. Mejor nada que una sesión que no existe.

export const RUTA = '/api/os/sesiones';
export const ZONA = 'America/Mexico_City';
export const ZONA_OTRAS = 'America/Bogota'; // Bogotá y Quito comparten hora (UTC−5)

export interface Sesion {
  id: string;
  titulo: string;
  inicio: Date;
  fin: Date;
}

const DSEM = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];
const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

/** La respuesta del API → sesiones válidas, por fecha. Lo que no se entiende se descarta. */
export function deApi(cuerpo: unknown): Sesion[] {
  const lista = cuerpo && typeof cuerpo === 'object' ? (cuerpo as { sesiones?: unknown }).sesiones : null;
  if (!Array.isArray(lista)) return [];
  const fuera: Sesion[] = [];
  for (const x of lista) {
    if (!x || typeof x !== 'object') continue;
    const { id, titulo, inicio, fin } = x as Record<string, unknown>;
    if (typeof id !== 'string' || typeof titulo !== 'string' || !titulo.trim() || typeof inicio !== 'string' || typeof fin !== 'string') continue;
    const i = new Date(inicio);
    const f = new Date(fin);
    if (Number.isNaN(i.getTime()) || Number.isNaN(f.getTime())) continue;
    fuera.push({ id, titulo: titulo.trim(), inicio: i, fin: f });
  }
  return fuera.sort((a, b) => a.inicio.getTime() - b.inicio.getTime());
}

/** La que sigue: la primera que no ha terminado (la que está en vivo cuenta). */
export function siguiente(lista: readonly Sesion[], ahora: Date = new Date()): Sesion | undefined {
  return lista.find((s) => s.fin.getTime() > ahora.getTime());
}

export const enVivo = (s: Sesion, ahora: Date = new Date()): boolean =>
  s.inicio.getTime() <= ahora.getTime() && ahora.getTime() < s.fin.getTime();

/** Un día de descanso del equipo (el título dice «Descanso», como el de fin de año): sale en el aviso,
 *  pero no es una sesión: sin «En vivo», sin botón para entrar y sin campana. */
export const esDescanso = (s: Sesion): boolean => /descans/i.test(s.titulo);

const partesCache = new Map<string, Intl.DateTimeFormat>();
function partes(d: Date, zona: string): Record<string, number> {
  let f = partesCache.get(zona);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', { timeZone: zona, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', hourCycle: 'h23' });
    partesCache.set(zona, f);
  }
  const r: Record<string, number> = {};
  for (const p of f.formatToParts(d)) if (p.type !== 'literal') r[p.type] = Number(p.value);
  return r;
}

/** «6:00 p. m.» en esa zona. */
export function hora(d: Date, zona: string = ZONA): string {
  const { hour = 0, minute = 0 } = partes(d, zona);
  const h = hour % 24;
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(minute).padStart(2, '0')} ${h < 12 ? 'a. m.' : 'p. m.'}`;
}

/** El día de calendario en esa zona, como número de días desde 1970 (para comparar días). */
function diaDe(d: Date, zona: string): number {
  const { year = 1970, month = 1, day = 1 } = partes(d, zona);
  return Date.UTC(year, month - 1, day) / 86_400_000;
}

/** «Hoy», «Mañana» o «Lun 21 dic», con el día de CDMX. */
export function cuando(s: Sesion, ahora: Date = new Date()): string {
  const dia = diaDe(s.inicio, ZONA);
  const hoy = diaDe(ahora, ZONA);
  if (dia === hoy) return 'Hoy';
  if (dia === hoy + 1) return 'Mañana';
  const f = new Date(dia * 86_400_000);
  return `${DSEM[f.getUTCDay()]} ${f.getUTCDate()} ${MES[f.getUTCMonth()]}`;
}

/** La campana suena si la sesión empezó hace menos de esto (al abrir el OS tarde, ya no). */
export const VENTANA_CAMPANA_MS = 10 * 60_000;

/** Cómo se anota que ya sonó la campana de una sesión (una por fecha, aunque se repita). */
export const marcaCampana = (s: Sesion): string => `${s.id}@${s.inicio.toISOString()}`;

/** ¿Suena la campana? Solo en los primeros minutos, si no está silenciada y no sonó ya. */
export function debeSonar(s: Sesion | undefined, ahora: Date, yaSono: string | null, silencio: boolean): boolean {
  if (!s || silencio || esDescanso(s) || !enVivo(s, ahora)) return false;
  return ahora.getTime() - s.inicio.getTime() < VENTANA_CAMPANA_MS && yaSono !== marcaCampana(s);
}

/** Milisegundos hasta que la tarjeta cambia sola (empieza o termina la que sigue); null si no hay. */
export function msAlCambio(lista: readonly Sesion[], ahora: Date = new Date()): number | null {
  const s = siguiente(lista, ahora);
  if (!s) return null;
  const t = ahora.getTime();
  return (s.inicio.getTime() > t ? s.inicio.getTime() : s.fin.getTime()) - t;
}

/** «6:00 p. m. CDMX». */
export const horaCdmx = (s: Sesion): string => `${hora(s.inicio, ZONA)} CDMX`;
/** «7:00 p. m. Bogotá y Quito». */
export const horaOtras = (s: Sesion): string => `${hora(s.inicio, ZONA_OTRAS)} Bogotá y Quito`;

let pedido: Promise<Sesion[]> | null = null;

/**
 * Las sesiones del API, una sola vez por visita (el aviso y la misión de Inicio comparten la
 * respuesta). Si falla, la próxima vez se vuelve a intentar.
 */
export function leerSesiones(): Promise<Sesion[]> {
  if (!pedido) {
    pedido = pedir().then((l) => {
      if (l === null) pedido = null;
      return l ?? [];
    });
  }
  return pedido;
}

/** null si no se pudo (sin sesión, sin red, 503): así se vuelve a intentar. */
async function pedir(): Promise<Sesion[] | null> {
  try {
    const r = await fetch(RUTA, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
    if (!r.ok || !(r.headers.get('content-type') ?? '').includes('application/json')) return null;
    return deApi(await r.json());
  } catch {
    return null;
  }
}

/** Para las pruebas: olvida la respuesta guardada. */
export function olvidarSesiones(): void {
  pedido = null;
}
