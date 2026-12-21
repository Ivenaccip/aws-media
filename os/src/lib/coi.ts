// COI (Contexto · Objetivo · Instrucciones) en el OS: el cliente de /api/coi y lo que la pantalla calcula.
//
// El contrato lo sirve server/coi_api.py (el mismo que usaba el Estudio):
//   GET  /api/coi/estado → {tope, usos, quedan, renueva_en_s, se_renueva, en_curso, gratis}
//   POST /api/coi {texto} → {coi, idioma, tope, usos, quedan, renueva_en_s, se_renueva}
//   POST /api/biblioteca/mios {titulo, prompt, categoria, origen: 'coi', clave} → lo guarda en «Míos»
// Errores: {detail: {codigo, texto, …}}; el `texto` ya viene listo para mostrarse.
//
// Lo que la persona escribe y lo que responde la IA NO se guardan en ningún lado: ni en el navegador
// (nada de localStorage) ni en el servidor. Solo se guarda el COI que la persona decide guardar.
// La lógica de aquí es la del Estudio (web/src/pantallas/coi/logica.ts), sin React.
import { llamar } from './pregunta';

export const MAX_TEXTO = 2000;
export const MAX_TITULO = 80;

export interface EstadoUso {
  tope: number;
  usos: number;
  quedan: number;
  renueva_en_s: number;
  se_renueva: string;
  en_curso: boolean;
  gratis: boolean;
}

export interface Coi {
  /** Cada bloque va SIN su encabezado. Los tres son null cuando la respuesta no trajo la estructura. */
  contexto: string | null;
  objetivo: string | null;
  instrucciones: string | null;
  /** Lo que respondió el modelo, entero. */
  completo: string;
  estructura_ok: boolean;
}

export type Idioma = 'es' | 'en';

export interface RespuestaCoi {
  coi: Coi;
  idioma: Idioma;
  tope: number;
  usos: number;
  quedan: number;
  renueva_en_s: number;
  se_renueva: string;
}

export const cargarEstado = (senal?: AbortSignal) => llamar<EstadoUso>('/api/coi/estado', senal ? { signal: senal } : {});

export const armar = (texto: string, senal?: AbortSignal) =>
  llamar<RespuestaCoi>('/api/coi', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ texto }),
    ...(senal ? { signal: senal } : {}),
  });

export interface Guardado {
  titulo: string;
  prompt: string;
  categoria: string;
  /** 32 hex por intento: repetir la misma no crea otro registro (doble clic, reintento). */
  clave: string;
}

export const guardarEnMios = (g: Guardado) =>
  llamar<{ prompt: { id: string; titulo: string; categoria: string } }>('/api/biblioteca/mios', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ titulo: g.titulo, prompt: g.prompt, para_que: '', categoria: g.categoria, etiquetas: [], origen: 'coi', clave: g.clave }),
  });

/** Una clave de 32 hex, aleatoria, para un intento de guardar. */
export function claveAleatoria(): string {
  const bytes = new Uint8Array(16);
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') crypto.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** Los caracteres como los cuenta el servidor (un emoji es uno). */
export const largo = (t: string): number => Array.from(t.trim()).length;

/** El aviso si el texto no se puede mandar; null si ya se puede. */
export function faltaTexto(t: string): string | null {
  const n = largo(t);
  if (n === 0) return 'Escribe qué necesitas para armar tu COI.';
  if (n > MAX_TEXTO) return `Tu texto pasa de ${MAX_TEXTO} caracteres. Acórtalo un poco.`;
  return null;
}

// ---------------------------------------------------------------------------
// Contador

export function contadorTexto(quedan: number, tope: number): string {
  if (quedan <= 0) return `Ya usaste tus ${tope} COI de hoy.`;
  if (quedan === 1) return `Te queda 1 COI de ${tope} hoy.`;
  return `Te quedan ${quedan} de ${tope} COI hoy.`;
}

/** «Faltan 5 h 20 min» a partir de los segundos que dice el servidor. Los minutos se redondean hacia arriba. */
export function faltanTexto(segundos: number): string {
  const s = Math.max(0, Math.floor(segundos));
  if (s < 60) return 'Falta menos de 1 min';
  const total = Math.ceil(s / 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return `Faltan ${m} min`;
  return m === 0 ? `Faltan ${h} h` : `Faltan ${h} h ${m} min`;
}

// ---------------------------------------------------------------------------
// Qué se copia y qué se propone guardar

export type ClaveBloque = 'ctx' | 'obj' | 'ins';
export const ORDEN: readonly ClaveBloque[] = ['ctx', 'obj', 'ins'];

/** Los encabezados siguen el idioma en que salió el COI: el modelo responde en el de la persona. */
export function encabezado(clave: ClaveBloque, idioma: Idioma): string {
  const es = { ctx: '#CONTEXTO', obj: '#OBJETIVO', ins: '#INSTRUCCIONES' };
  const en = { ctx: '#CONTEXT', obj: '#OBJECTIVE', ins: '#INSTRUCTIONS' };
  return (idioma === 'en' ? en : es)[clave];
}

export function cuerpoDe(coi: Coi, clave: ClaveBloque): string {
  const t = clave === 'ctx' ? coi.contexto : clave === 'obj' ? coi.objetivo : coi.instrucciones;
  return (t ?? '').trim();
}

/** Lo que copian «Copiar» y «Guardar»: los tres bloques en un solo texto, o lo que respondió el modelo si no trajo la estructura. */
export function textoTodo(coi: Coi, idioma: Idioma): string {
  if (!coi.estructura_ok) return coi.completo.trim();
  return ORDEN.map((c) => `${encabezado(c, idioma)}\n${cuerpoDe(coi, c)}`).join('\n\n');
}

const SIN_MARCAS = (t: string) => t.replace(/\*\*/g, '').replace(/^[\s#*_>-]+/, '').trim();

/** El título que se propone al guardar: la primera frase del objetivo, de hasta `max` caracteres (con «…» si hubo que cortarla). */
export function primeraFrase(coi: Coi, max = MAX_TITULO): string {
  const fuente = coi.estructura_ok ? (coi.objetivo ?? '') : coi.completo;
  const linea = fuente.split('\n').map(SIN_MARCAS).find((l) => l.length > 0) ?? '';
  const frase = /^.*?[.!?…](?=\s|$)/u.exec(linea)?.[0] ?? linea;
  const letras = Array.from(frase.replace(/[.\s]+$/u, '').trim());
  if (letras.length <= max) return letras.join('');
  const corte = letras.slice(0, max - 1);
  const ultimoEspacio = corte.lastIndexOf(' ');
  // corta en la última palabra entera, salvo que eso deje casi nada
  const hasta = ultimoEspacio > max * 0.5 ? corte.slice(0, ultimoEspacio) : corte;
  return hasta.join('').replace(/[\s,;:.-]+$/u, '') + '…';
}

/** Lo que se ve en el cuadro: el texto que se copia, sin los `**` de las negritas. Dentro de un bloque de código no se toca nada. */
export function textoMostrado(coi: Coi, idioma: Idioma): string {
  let dentro = false;
  return textoTodo(coi, idioma)
    .split('\n')
    .map((l) => {
      if (/^\s*```/.test(l)) {
        dentro = !dentro;
        return l;
      }
      return dentro ? l : l.replace(/\*\*/g, '');
    })
    .join('\n');
}

const ENCABEZADO = /^#(?:CONTEXTO|OBJETIVO|INSTRUCCIONES|CONTEXT|OBJECTIVE|INSTRUCTIONS)$/;

/** ¿Esta línea es el encabezado de un bloque (#CONTEXTO, #OBJECTIVE…)? Esas se pintan en negritas. */
export const esEncabezado = (linea: string): boolean => ENCABEZADO.test(linea.trim());

/** Los números del día que trae un 429 (`agotado`, `demasiados_intentos`) en su `detail`. */
export function renuevaDe(extra: Record<string, unknown> | undefined): number | null {
  const s = extra?.renueva_en_s;
  return typeof s === 'number' && Number.isFinite(s) ? s : null;
}

/** Las categorías para guardar un COI en «Míos» (las de server/biblioteca_api.py; «Guion y texto» va primero). */
export const CATEGORIAS_MIOS: readonly { clave: string; nombre: string }[] = [
  { clave: 'guion', nombre: 'Guion y texto' },
  { clave: 'imagen', nombre: 'Imagen' },
  { clave: 'video', nombre: 'Video' },
  { clave: 'investigacion', nombre: 'Investigación' },
  { clave: 'aprender', nombre: 'Aprender' },
  { clave: 'web', nombre: 'Sitios web' },
  { clave: 'seguridad', nombre: 'Seguridad' },
];
