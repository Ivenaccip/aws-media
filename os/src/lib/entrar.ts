// OS·40 — el cliente de «Entrar» (contrato: docs/os-v4/OS40-ENTRAR.md, back de Fase 1).
//
// Cuatro POST públicos a /api/os/entrar/*, con `Content-Type: application/json` exacto y sin
// sesión (quien los usa todavía no entra). Los errores llegan como {detail: {codigo, texto, …}}:
// el `texto` ya viene listo para mostrarse y la pantalla decide por el `codigo`.
//
// Si no hay API detrás (el OS corriendo solo con Vite, o un servidor estático), el resultado es
// `sin_api` y la pantalla sigue con la muestra de siempre (`MIEMBROS` de data/contenido.ts).
import type { Tokens } from './sesion';

export const BASE = '/api/os/entrar';
/** = LARGO_MINIMO_BUSQUEDA de pipeline/entrar.py (letras, sin contar espacios). */
export const MIN_LETRAS = 3;
/** = DIGITOS de pipeline/entrar.py. */
export const DIGITOS = 6;
/** = LARGO_MINIMO_CLAVE de pipeline/entrar.py. */
export const MIN_CLAVE = 8;

export const SIN_CONEXION = 'No hay conexión. Revisa tu internet e inténtalo de nuevo.';
export const NO_RESPONDE = 'Ahorita no se puede entrar. Inténtalo más tarde.';
export const REQUISITOS_CLAVE = `Al menos ${MIN_CLAVE} caracteres, con una mayúscula, una minúscula, un número y un símbolo (como ! o #).`;

/** Una persona de la búsqueda: «Ana L.» y el mes en que entró. Nunca el correo. */
export interface Persona {
  ref: string;
  nombre: string;
  /** «2026-10», o null si no se sabe. */
  desde: string | null;
  /** Su foto de Skool, ya dentro de la respuesta («data:image/jpeg;base64,…»). Sin ella, iniciales. */
  foto?: string;
}

export interface Busqueda {
  resultados: Persona[];
  /** Hay más de 5: que escriba también su apellido. */
  mas: boolean;
  /** Sin resultados: lo que se le dice, tal cual. */
  texto?: string;
}

export interface Enviado {
  estado: 'enviado';
  minutos: number;
}

export type Entrada = { estado: 'listo'; tokens: Tokens } | { estado: 'clave_creada' };

export type Resultado<T> =
  | { tipo: 'ok'; datos: T }
  | { tipo: 'error'; codigo: string; texto: string; extra: Record<string, unknown> }
  | { tipo: 'sin_api' };

function detalle(cuerpo: unknown): Record<string, unknown> {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail;
    if (d && typeof d === 'object') return d as Record<string, unknown>;
    if (typeof d === 'string') return { texto: d };
  }
  return {};
}

/**
 * Qué hacer con una respuesta. Puro, para probarlo sin red:
 *   no es JSON (el index.html de un servidor estático) → sin_api
 *   200 → ok · 404 sin código → sin_api (no hay ruta: el API todavía no trae OS·40)
 *   lo demás → error con el {codigo, texto} del servidor y sus extras (segundos, intentos_restantes, campo)
 */
export function interpretar<T>(estado: number, cuerpo: unknown, esJson: boolean): Resultado<T> {
  if (!esJson) return { tipo: 'sin_api' };
  if (estado === 200) return { tipo: 'ok', datos: cuerpo as T };
  const { codigo, texto, ...extra } = detalle(cuerpo);
  if (estado === 404 && typeof codigo !== 'string') return { tipo: 'sin_api' };
  return {
    tipo: 'error',
    codigo: typeof codigo === 'string' && codigo ? codigo : `http_${estado}`,
    texto: typeof texto === 'string' && texto.trim() ? texto : NO_RESPONDE,
    extra,
  };
}

async function llamar<T>(ruta: string, cuerpo: Record<string, string>): Promise<Resultado<T>> {
  let r: Response;
  try {
    r = await fetch(`${BASE}/${ruta}`, {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(cuerpo),
    });
  } catch {
    return navigator.onLine === false ? { tipo: 'error', codigo: 'sin_conexion', texto: SIN_CONEXION, extra: {} } : { tipo: 'sin_api' };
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
  return interpretar<T>(r.status, datos, esJson);
}

export const buscar = (texto: string) => llamar<Busqueda>('buscar', { texto: texto.trim() });
export const pedirCodigo = (ref: string) => llamar<Enviado>('codigo', { ref });
export const conClave = (ref: string, clave: string) => llamar<Entrada>('clave', { ref, clave });
export const nuevaClave = (ref: string, codigo: string, clave: string) => llamar<Entrada>('nueva-clave', { ref, codigo, clave });

/** Letras que cuenta el servidor para dejar buscar (sin espacios). Un correo completo también vale. */
export function sePuedeBuscar(texto: string): boolean {
  const t = texto.trim();
  if (/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(t)) return true;
  return t.replace(/\s+/g, '').length >= MIN_LETRAS;
}

/** «123 456» o «123-456» → «123456» (lo mismo acepta el servidor). */
export const soloDigitos = (t: string): string => t.replace(/\D/g, '').slice(0, DIGITOS);

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

/** «2026-10» → «octubre de 2026». '' si no se puede leer. */
export function mesDe(desde: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})/.exec(desde ?? '');
  if (!m) return '';
  const mes = MESES[Number(m[2]) - 1];
  return mes ? `${mes} de ${m[1]}` : '';
}

/** Cuenta regresiva de un 429 `espera`: los segundos que trae, o 60 si no trae. */
export function segundosDeEspera(extra: Record<string, unknown>): number {
  const s = extra.segundos;
  return typeof s === 'number' && s > 0 ? Math.ceil(s) : 60;
}

/** Los errores con los que ya no hay nada que hacer en la pantalla: hay que escribir en Skool. */
export const SIN_SALIDA: readonly string[] = ['sin_acceso', 'en_revision', 'solo_lista_blanca'];
