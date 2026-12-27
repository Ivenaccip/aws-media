// El «Diccionario de la IA»: páginas públicas del mismo sitio, fuera del OS (server/diccionario).
// Las palabras de una respuesta y las de una clase las manda el back; aquí solo se revisan.
export const DICCIONARIO = '/temario';

export interface Palabra {
  id: string;
  nombre: string;
  significado: string;
}

export const paginaDe = (p: Pick<Palabra, 'id'>): string => `${DICCIONARIO}/${p.id}`;

/** Las palabras que mandó el back. Lo que no tenga la forma se quita; sin la lista (el back de antes), []. */
export function palabrasDe(v: unknown): Palabra[] {
  const salida: Palabra[] = [];
  for (const x of Array.isArray(v) ? v : []) {
    if (!x || typeof x !== 'object') continue;
    const { id, nombre, significado } = x as Record<string, unknown>;
    // el id va en la dirección: solo letras, números y guiones
    if (typeof id !== 'string' || !/^[a-z0-9-]+$/.test(id) || typeof nombre !== 'string' || !nombre) continue;
    salida.push({ id, nombre, significado: typeof significado === 'string' ? significado : '' });
  }
  return salida;
}

/** La pregunta que llega puesta desde la página de una palabra (`#/herramientas/pregunta?palabra=Token`). */
export function preguntaDe(hash: string): string {
  const palabra = (new URLSearchParams(hash.split('?')[1] ?? '').get('palabra') ?? '').replace(/\s+/g, ' ').trim();
  return palabra && palabra.length <= 60 ? `¿Qué es «${palabra}» y cómo lo uso? Explícamelo con un ejemplo de las clases.` : '';
}

const LLAVE_PREGUNTA = 'os-pregunta-pendiente';

/** Llegó con una palabra pero sin sesión: se guarda (solo en esta pestaña) para después de Entrar. */
export function guardaPregunta(hash: string): void {
  const p = preguntaDe(hash);
  try {
    if (p) window.sessionStorage.setItem(LLAVE_PREGUNTA, p);
  } catch {
    /* sin sessionStorage, escribe la pregunta a mano */
  }
}

export function preguntaPendiente(): string {
  try {
    return window.sessionStorage.getItem(LLAVE_PREGUNTA) ?? '';
  } catch {
    return '';
  }
}

export function olvidaPregunta(): void {
  try {
    window.sessionStorage.removeItem(LLAVE_PREGUNTA);
  } catch {
    /* nada que olvidar */
  }
}
