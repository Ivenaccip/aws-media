// El cliente del panel. Pide /api/admin/panel/<vista> en el MISMO dominio: la
// sesión es la cookie `token` del pool de Cognito (D-H6: el OS se sirve junto al
// API). Los datos de muestra salen SOLO cuando no hay ningún API detrás (el OS
// corriendo solo con Vite, o un servidor estático): ahí no hay nada real que
// confundir. Un entorno con API que todavía lee Aurora (`no_nube`) es un error con
// el texto del servidor, nunca la muestra: la pantalla ya no lleva aviso de muestra
// y un admin no debe tomarla por lo real. Si el servidor dice que no eres admin, no
// se enseña nada (ni la muestra).
import type { Datos, Vista } from './tipos';

export const PREFIJO = '/api/admin/panel';

export type Resultado<T> =
  | { tipo: 'real'; datos: T }
  | { tipo: 'muestra'; datos: T; motivo: string }
  | { tipo: 'error'; motivo: string };

/** Lo que filtra la vista de costos: el mes («2026-12») y la herramienta («coi»; vacío = todas). */
export interface FiltroCostos {
  mes?: string;
  herramienta?: string;
}

/** La ruta de una vista. El filtro solo aplica a costos. */
export function ruta(vista: Vista, filtro: FiltroCostos = {}): string {
  if (vista !== 'costos') return `${PREFIJO}/${vista}`;
  const q = new URLSearchParams();
  if (filtro.mes) q.set('mes', filtro.mes);
  if (filtro.herramienta) q.set('herramienta', filtro.herramienta);
  const s = q.toString();
  return s ? `${PREFIJO}/costos?${s}` : `${PREFIJO}/costos`;
}

/** El `{codigo, texto}` de un error del panel, si el cuerpo lo trae. */
function detalle(cuerpo: unknown): { codigo?: string; texto?: string } {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail;
    if (d && typeof d === 'object') return d as { codigo?: string; texto?: string };
    if (typeof d === 'string') return { texto: d };
  }
  return {};
}

/**
 * Qué hacer con una respuesta del servidor. Puro, para probarlo sin red:
 *   200 → lo real · 401 → inicia sesión · 403 → no eres admin (sin muestra)
 *   404 sin código → no hay API detrás: la muestra (con código, es error del panel)
 *   lo demás (503 no_nube, 503 no_disponible, 422, 5xx) → error con el texto del servidor
 */
export function interpretar<T>(estado: number, cuerpo: unknown, muestra: T): Resultado<T> {
  if (estado === 200) return { tipo: 'real', datos: cuerpo as T };
  const d = detalle(cuerpo);
  if (estado === 401) return { tipo: 'error', motivo: 'Inicia sesión con tu cuenta de administrador para ver el panel.' };
  if (estado === 403) return { tipo: 'error', motivo: d.texto ?? 'Solo para administradores' };
  // un 404 CON código es del panel (p. ej. `no_existe` de Comunicación): error, no la muestra
  if (estado === 404 && !d.codigo) return { tipo: 'muestra', datos: muestra, motivo: 'No hay API detrás de esta página.' };
  return { tipo: 'error', motivo: d.texto ?? `El panel no respondió bien (${estado}). Inténtalo en unos minutos.` };
}

/** Lo que dice la pantalla cuando ni siquiera hubo respuesta (sin red, o el OS corre solo con Vite). */
export const SIN_API = 'No hay API detrás de esta página: sin red, o el OS corre solo con Vite.';

export function pedir<V extends Vista>(vista: V, muestra: Datos[V], filtro: FiltroCostos = {}): Promise<Resultado<Datos[V]>> {
  return pedirRuta(ruta(vista, filtro), muestra);
}

/** Un GET del panel a cualquier ruta, con las mismas reglas que `interpretar`. */
export async function pedirRuta<T>(url: string, muestra: T): Promise<Resultado<T>> {
  let r: Response;
  try {
    r = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
  } catch {
    return { tipo: 'muestra', datos: muestra, motivo: SIN_API };
  }
  const tipo = r.headers.get('content-type') ?? '';
  if (!tipo.includes('application/json')) {
    // un servidor estático (Vite, o el 404 en HTML) no es el API
    return { tipo: 'muestra', datos: muestra, motivo: SIN_API };
  }
  let cuerpo: unknown = null;
  try {
    cuerpo = await r.json();
  } catch {
    cuerpo = null;
  }
  return interpretar(r.status, cuerpo, muestra);
}

