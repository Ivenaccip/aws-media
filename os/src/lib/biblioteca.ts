// La Biblioteca de prompts en el OS: el cliente de /api/biblioteca y lo que la pantalla calcula.
//
// El contrato lo sirve server/biblioteca_api.py (el mismo que usaba el Estudio):
//   GET    /api/biblioteca              → {categorias, casa, mios, fijados, limites}
//   PUT    /api/biblioteca/fijados      {ids, esperada} → {fijados} · 409 «cambiaron» trae los vigentes
//   DELETE /api/biblioteca/mios/{id}    → {ok}
// «Míos» se guardan desde COI (lib/coi.ts). Errores: {detail: {codigo, texto, …}}.
//
// Reglas de la pantalla (las del diseño que aprobó el dueño):
//   · Los huecos [ASÍ] del prompt se vuelven campos; lo que no se llena se copia entre corchetes.
//   · Un prompt que trae `skill` no tiene huecos: sus corchetes son parte del texto.
//   · «Abrir en ChatGPT» y «Abrir en Claude» solo con prompts de hasta 1500 caracteres (la liga lo lleva
//     escrito en la dirección); los largos se copian.
//   · Nada de esto pasa por nuestros servidores: la liga abre la IA de la persona.
import { llamar } from './pregunta';

export const RUTA = '/api/biblioteca';
export const MAX_FIJADOS = 3;
/** Hasta aquí el prompt cabe en la dirección de ChatGPT o Claude. */
export const MAX_EN_LIGA = 1500;
/** Desde aquí el prompt se muestra recortado, con «Ver el prompt completo». */
export const LARGO = 700;
export const TODAS = 'todas';

export interface Categoria {
  clave: string;
  nombre: string;
}

export interface Prompt {
  id: string;
  titulo: string;
  para_que: string;
  prompt: string;
  categoria: string;
  etiquetas: string[];
  lleva_a: string | null;
  /** «/feynman»: al terminar, el prompt ofrece guardarse como skill. Solo en los de la casa. */
  skill?: string | null;
  /** Solo en «míos». */
  origen?: string;
  creado?: string;
}

export interface Datos {
  categorias: Categoria[];
  casa: Prompt[];
  mios: Prompt[];
  fijados: string[];
  limites?: Record<string, number>;
}

export const cargar = (senal?: AbortSignal) => llamar<Datos>(RUTA, senal ? { signal: senal } : {});

export const fijar = (ids: string[], esperada: string[]) =>
  llamar<{ fijados: string[] }>(`${RUTA}/fijados`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids, esperada }),
  });

export const borrarMio = (id: string) => llamar<{ ok: boolean }>(`${RUTA}/mios/${encodeURIComponent(id)}`, { method: 'DELETE' });

// ---------------------------------------------------------------------------
// Buscar y filtrar

/** Sin acentos ni mayúsculas: «Guión» y «guion» son lo mismo. */
export const normal = (t: string): string => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Los que tienen la búsqueda en el título, el para qué, las etiquetas o el texto. */
export function porTexto(items: readonly Prompt[], q: string): Prompt[] {
  const b = normal(q.trim());
  if (!b) return [...items];
  return items.filter((p) => normal([p.titulo, p.para_que, p.etiquetas.join(' '), p.prompt].join(' ')).includes(b));
}

export const porCategoria = (items: readonly Prompt[], cat: string): Prompt[] =>
  cat === TODAS ? [...items] : items.filter((p) => p.categoria === cat);

/** Los filtros con su cuenta: «Todas 18», y luego solo las categorías que tienen algo (o la elegida). */
export function chips(items: readonly Prompt[], categorias: readonly Categoria[], elegida: string): { clave: string; nombre: string; n: number }[] {
  const fuera = [{ clave: TODAS, nombre: 'Todas', n: items.length }];
  for (const c of categorias) {
    const n = items.filter((p) => p.categoria === c.clave).length;
    if (n || c.clave === elegida) fuera.push({ clave: c.clave, nombre: c.nombre, n });
  }
  return fuera;
}

export const nombreDe = (categorias: readonly Categoria[], clave: string): string =>
  categorias.find((c) => c.clave === clave)?.nombre ?? clave;

// ---------------------------------------------------------------------------
// Huecos

const HUECO = /(\[[^\]\n]+\])/;

/** Los huecos del prompt, sin repetir y en orden: «[PRODUCTO]» → «PRODUCTO». Ninguno si trae skill. */
export function huecos(p: Pick<Prompt, 'prompt' | 'skill'>): string[] {
  if (p.skill) return [];
  const vistos: string[] = [];
  for (const m of p.prompt.matchAll(/\[([^\]\n]+)\]/g)) if (!vistos.includes(m[1]!)) vistos.push(m[1]!);
  return vistos;
}

/** «PÚBLICO OBJETIVO» → «Público objetivo» (la etiqueta del campo). */
export const etiquetaHueco = (h: string): string => h.charAt(0).toUpperCase() + h.slice(1).toLowerCase();

export interface Trozo {
  txt: string;
  /** null: texto normal · false: hueco sin llenar · true: hueco ya llenado */
  hueco: boolean | null;
}

/** El prompt en trozos, con cada hueco reemplazado por lo que se llenó (o tal cual, si no). */
export function trozos(p: Pick<Prompt, 'prompt' | 'skill'>, vals: Record<string, string>): Trozo[] {
  if (p.skill || !huecos(p).length) return [{ txt: p.prompt, hueco: null }];
  return p.prompt
    .split(HUECO)
    .filter(Boolean)
    .map((parte) => {
      const m = /^\[([^\]\n]+)\]$/.exec(parte);
      if (!m) return { txt: parte, hueco: null };
      const v = (vals[m[1]!] ?? '').trim();
      return v ? { txt: v, hueco: true } : { txt: parte, hueco: false };
    });
}

/** Lo que se copia: el prompt con lo que se llenó. */
export const final = (p: Pick<Prompt, 'prompt' | 'skill'>, vals: Record<string, string>): string =>
  trozos(p, vals).map((t) => t.txt).join('');

/** Las ligas que abren la IA con el prompt escrito, o null si es largo y hay que copiarlo. */
export function ligas(texto: string): { chatgpt: string; claude: string } | null {
  if (Array.from(texto).length > MAX_EN_LIGA) return null;
  const q = encodeURIComponent(texto);
  return { chatgpt: `https://chatgpt.com/?q=${q}`, claude: `https://claude.ai/new?q=${q}` };
}

/** «12,475 caracteres» */
export const caracteres = (t: string): string => `${Array.from(t).length.toLocaleString('es-MX')} caracteres`;

// ---------------------------------------------------------------------------
// Fijados

/** La lista nueva al tocar el alfiler de `id`; null si ya hay 3 y no se puede fijar otro. */
export function alternar(fijados: readonly string[], id: string): string[] | null {
  if (fijados.includes(id)) return fijados.filter((x) => x !== id);
  if (fijados.length >= MAX_FIJADOS) return null;
  return [...fijados, id];
}

/** Lo que el servidor manda como vigente en un 409 «cambiaron»; null si no lo trae. */
export function vigentesDe(extra: Record<string, unknown> | undefined): string[] | null {
  const f = extra?.fijados;
  return Array.isArray(f) && f.every((x) => typeof x === 'string') ? (f as string[]) : null;
}
