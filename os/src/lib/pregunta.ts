// «Pregúntale a la clase» (R4 · OS·43.2): el cliente de /api/os/pregunta.
//
// El contrato lo arma pipeline/aula_pregunta.py y lo sirve server/os_pregunta_api.py:
//   GET  /api/os/pregunta/estado → {tope, usos, quedan, renueva_en_s, se_renueva, encendida}
//   POST /api/os/pregunta {texto} → {cobertura, mejor, otras, ruta, antes, tope, usos, quedan, …}
//     y, desde la respuesta escrita (24 dic 2026, back de Fase 1): respuesta: {parrafos: [{texto,
//     citas: [n…]}]} | null, fuentes: [{n, leccion_id, curso, titulo, url, inicio_s, fragmento}],
//     fuera_de_tema (solo la línea amable del back) y guarda (también en GET /estado).
// Errores: {detail: {codigo, texto, …}}; el `texto` ya viene listo para mostrarse.
//
// Reglas de la pantalla:
//   · La respuesta escrita la escribe una IA y contesta SIEMPRE (lo decidió el dueño el 24 dic 2026):
//     un párrafo con citas sale de las clases; uno con `citas: []` es información general y se nota.
//     «ninguna» lleva un aviso arriba y no lista fuentes. Si el back no manda `respuesta` ni `fuentes`
//     (el de antes), la pantalla enseña la clase y el minuto como siempre, sin IA.
//   · «Guardamos tu pregunta…» sale solo si el back dice `guarda: true`.
//   · Todo se pinta como texto, nunca como HTML. La pregunta no se guarda en el navegador.
//   · Una liga que no es http(s), o que sigue siendo la de relleno «POR-LLENAR», no se vuelve enlace.
//   · La respuesta de muestra sale SOLO cuando no hay API detrás (Vite solo o un servidor estático),
//     como en el panel: un error del API nunca se tapa con la muestra.

import { esLocal } from './sesion';

export const BASE = '/api/os/pregunta';
export const MIN_TEXTO = 10;
export const MAX_TEXTO = 500;

export type Cobertura = 'alta' | 'parcial' | 'ninguna';

export interface Cuenta {
  tope: number;
  usos: number;
  quedan: number;
  renueva_en_s?: number;
  se_renueva?: string;
}

export interface EstadoPregunta extends Cuenta {
  /** false: faltan los umbrales (se calibran en R7) o la clave de Pinecone. */
  encendida: boolean;
  /** true: el back guarda la pregunta, sin el nombre, para mejorar las clases. */
  guarda?: boolean;
}

export interface Mejor {
  leccion_id: string;
  titulo: string;
  url: string;
  inicio_s: number | null;
  fragmento: string;
}

export interface Otra {
  leccion_id: string;
  titulo: string;
  url: string;
  inicio_s: number | null;
}

export interface Tramo {
  inicio_s: number | null;
  fin_s: number | null;
  fragmento: string;
}

export interface Parada {
  leccion_id: string;
  familia: string | null;
  curso: string;
  orden: number;
  titulo: string;
  url: string;
  tramos: Tramo[];
}

export interface Antes {
  leccion_id: string;
  orden: number;
  titulo: string;
  url: string;
}

export interface Respuesta extends Cuenta {
  cobertura: Cobertura;
  mejor: Mejor | null;
  otras: Otra[];
  ruta: Parada[];
  antes: Antes | null;
  /** La respuesta escrita (back nuevo). Sin la llave, el back es el de antes. */
  respuesta?: unknown;
  fuentes?: unknown;
  /** Palabras del diccionario que salen en la respuesta (lib/diccionario.ts las revisa). */
  palabras?: unknown;
  /** La pregunta no es de las clases: solo la línea amable del back, sin aviso ni fuentes. */
  fuera_de_tema?: boolean;
  guarda?: boolean;
}

/** Una clase de donde salió la respuesta escrita; `n` es el número con que la citan los párrafos. */
export interface Fuente {
  n: number;
  leccion_id: string;
  curso: string;
  titulo: string;
  url: string;
  inicio_s: number | null;
  fragmento: string;
}

export interface Parrafo {
  texto: string;
  /** Solo los números que sí están en `fuentes`, sin repetir y en orden. */
  citas: number[];
}

export interface Escrita {
  parrafos: Parrafo[];
  fuentes: Fuente[];
}

/** Lo que pasó con una llamada. Puro: se arma con `interpretar` a partir del estado HTTP y el cuerpo. */
export type Resultado<T> =
  | { tipo: 'ok'; datos: T }
  /** No hay API detrás (solo en local): la pantalla enseña la muestra y lo dice. */
  | { tipo: 'sin_api' }
  /** 401: no hay sesión de Cognito (la cookie `token`). */
  | { tipo: 'sin_sesion'; texto: string }
  /** `extra`: lo demás que trae el `detail` del servidor (p. ej. `fijados` en un 409 de la Biblioteca). */
  | { tipo: 'error'; codigo: string; texto: string; cuenta?: Cuenta; extra?: Record<string, unknown> };

export const SIN_SESION = 'Entra con tu cuenta de Irremplazables para preguntarle a la clase.';
export const SIN_CONEXION = 'No hay conexión. Revisa tu internet e inténtalo de nuevo.';
export const NO_CONTESTA = 'No pudimos conectar con Irremplazables OS. Inténtalo en unos minutos; si sigue igual, avísanos en Skool.';

/**
 * «Sin API» solo enseña la muestra en local (el OS corriendo con Vite). Fuera de local es que el
 * servidor no contestó: un error, nunca la vista de muestra (24 dic 2026, como Entrar y el roadmap).
 */
export function sinMuestraFuera<T>(r: Resultado<T>, local: boolean): Resultado<T> {
  return r.tipo === 'sin_api' && !local ? { tipo: 'error', codigo: 'sin_api', texto: NO_CONTESTA } : r;
}

function detalle(cuerpo: unknown): Record<string, unknown> {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail;
    if (d && typeof d === 'object') return d as Record<string, unknown>;
    if (typeof d === 'string') return { texto: d };
  }
  return {};
}

/** Lo del `detail` que ya tiene su lugar en el resultado; lo demás va en `extra`. */
const CONOCIDAS = new Set(['codigo', 'texto', 'tope', 'usos', 'quedan']);

function cuentaDe(d: Record<string, unknown>): Cuenta | undefined {
  const { tope, usos, quedan } = d;
  if (typeof tope === 'number' && typeof usos === 'number' && typeof quedan === 'number') return { tope, usos, quedan };
  return undefined;
}

/**
 * Qué hacer con una respuesta del servidor:
 *   2xx → ok · 401 → entrar con su cuenta · 404 sin código → no hay API (la muestra)
 *   lo demás → error con el `{codigo, texto}` del servidor (y la cuenta del día, si la trae).
 * `esJson` = la respuesta dice ser JSON; un 200 en HTML es el index.html de un servidor estático.
 * También lo usan la Biblioteca y COI (lib/biblioteca.ts, lib/coi.ts): mismo contrato de errores.
 */
export function interpretar<T>(estado: number, cuerpo: unknown, esJson = true): Resultado<T> {
  if (!esJson) return { tipo: 'sin_api' };
  if (estado >= 200 && estado < 300) return { tipo: 'ok', datos: cuerpo as T };
  const d = detalle(cuerpo);
  const codigo = typeof d.codigo === 'string' ? d.codigo : '';
  const texto = typeof d.texto === 'string' && d.texto.trim() ? d.texto : '';
  if (estado === 401) return { tipo: 'sin_sesion', texto: texto || SIN_SESION };
  if (estado === 404 && !codigo) return { tipo: 'sin_api' };
  const r: Resultado<T> = {
    tipo: 'error',
    codigo: codigo || `http_${estado}`,
    texto: texto || `Algo salió mal (HTTP ${estado}). Inténtalo en unos minutos.`,
  };
  const c = cuentaDe(d);
  if (c) r.cuenta = c;
  const extra = Object.fromEntries(Object.entries(d).filter(([k]) => !CONOCIDAS.has(k)));
  if (Object.keys(extra).length) r.extra = extra;
  return r;
}

export async function llamar<T>(ruta: string, init: RequestInit): Promise<Resultado<T>> {
  return sinMuestraFuera(await llamarCrudo<T>(ruta, init), esLocal());
}

async function llamarCrudo<T>(ruta: string, init: RequestInit): Promise<Resultado<T>> {
  let r: Response;
  try {
    r = await fetch(ruta, { credentials: 'same-origin', ...init, headers: { Accept: 'application/json', ...(init.headers ?? {}) } });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    // sin red, o el OS corre solo con Vite y nadie contesta
    return navigator.onLine === false ? { tipo: 'error', codigo: 'sin_conexion', texto: SIN_CONEXION } : { tipo: 'sin_api' };
  }
  const esJson = (r.headers.get('content-type') ?? '').includes('application/json');
  let cuerpo: unknown = null;
  if (esJson) {
    try {
      cuerpo = await r.json();
    } catch {
      cuerpo = null;
    }
  }
  return interpretar<T>(r.status, cuerpo, esJson);
}

export const pedirEstado = (senal?: AbortSignal) =>
  llamar<EstadoPregunta>(`${BASE}/estado`, senal ? { signal: senal } : {});

export const preguntar = (texto: string, senal?: AbortSignal) =>
  llamar<Respuesta>(BASE, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ texto }),
    ...(senal ? { signal: senal } : {}),
  });

/** El texto como lo cuenta el servidor: los espacios seguidos valen uno y las orillas no cuentan. */
export const limpio = (t: string): string => t.split(/\s+/).filter(Boolean).join(' ');

/** Caracteres como los cuenta Python (`len`): un emoji vale uno, no dos. */
export const largo = (t: string): number => Array.from(limpio(t)).length;

/** El aviso si el texto no se puede mandar todavía; null si ya se puede. */
export function faltaTexto(t: string): string | null {
  const n = largo(t);
  if (n === 0) return 'Escribe tu pregunta.';
  if (n < MIN_TEXTO) return `Escribe un poco más: mínimo ${MIN_TEXTO} caracteres.`;
  if (n > MAX_TEXTO) return `Tu pregunta pasa de ${MAX_TEXTO} caracteres: acórtala.`;
  return null;
}

/** 760 → «12:40» · 3725 → «1:02:05». null o negativo → null (texto de la lección, sin minuto). */
export function minuto(s: number | null | undefined): string | null {
  if (typeof s !== 'number' || !Number.isFinite(s) || s < 0) return null;
  const t = Math.floor(s);
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const ss = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

/** «12:40–18:10», «12:40» si no hay fin (o es el mismo minuto), null si no hay inicio. */
export function tramo(t: Pick<Tramo, 'inicio_s' | 'fin_s'>): string | null {
  const a = minuto(t.inicio_s);
  if (!a) return null;
  const b = minuto(t.fin_s);
  return b && b !== a ? `${a}–${b}` : a;
}

const DE_RELLENO = /POR-LLENAR/i;

/** La liga si se puede abrir (http/https y no de relleno); si no, null y la pantalla no la vuelve enlace. */
export function ligaSegura(url: string | null | undefined): string | null {
  if (!url || DE_RELLENO.test(url)) return null;
  try {
    const u = new URL(url);
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.href : null;
  } catch {
    return null;
  }
}

export interface GrupoRuta {
  curso: string;
  familia: string | null;
  paradas: Parada[];
}

/** La ruta agrupada por curso, sin cambiar el orden del Aula que ya trae el servidor. */
export function agruparRuta(ruta: readonly Parada[]): GrupoRuta[] {
  const grupos: GrupoRuta[] = [];
  for (const p of ruta) {
    const ultimo = grupos[grupos.length - 1];
    if (ultimo && ultimo.curso === p.curso) ultimo.paradas.push(p);
    else grupos.push({ curso: p.curso, familia: p.familia, paradas: [p] });
  }
  return grupos;
}

/** Las lecciones que se listan bajo la respuesta: la ruta si la hay (trae minutos y tramos); si no, «otras». */
export function hayMas(r: Respuesta): 'ruta' | 'otras' | null {
  if (r.ruta.some((p) => p.leccion_id !== r.mejor?.leccion_id)) return 'ruta';
  if (r.otras.length) return 'otras';
  return null;
}

const txt = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');

/**
 * La respuesta escrita, revisada: fuentes con número entero ≥ 1 y sin repetir (en orden), párrafos con
 * texto y citas que existen. null si el back no manda `respuesta` ni `fuentes` (el de antes): la pantalla
 * sigue como siempre. Con `respuesta: null` (p. ej. cobertura «ninguna») quedan 0 párrafos.
 */
export function escrita(r: Pick<Respuesta, 'respuesta' | 'fuentes'>): Escrita | null {
  if (r.respuesta === undefined && r.fuentes === undefined) return null;
  const vistos = new Set<number>();
  const fuentes: Fuente[] = [];
  for (const f of Array.isArray(r.fuentes) ? r.fuentes : []) {
    if (!f || typeof f !== 'object') continue;
    const o = f as Record<string, unknown>;
    const n = o.n;
    if (typeof n !== 'number' || !Number.isInteger(n) || n < 1 || vistos.has(n)) continue;
    const titulo = txt(o.titulo);
    if (!titulo) continue;
    vistos.add(n);
    fuentes.push({
      n,
      leccion_id: txt(o.leccion_id),
      curso: txt(o.curso),
      titulo,
      url: typeof o.url === 'string' ? o.url : '',
      inicio_s: typeof o.inicio_s === 'number' && Number.isFinite(o.inicio_s) && o.inicio_s >= 0 ? o.inicio_s : null,
      fragmento: txt(o.fragmento),
    });
  }
  fuentes.sort((a, b) => a.n - b.n);
  const parrafos: Parrafo[] = [];
  const crudos = r.respuesta && typeof r.respuesta === 'object' ? (r.respuesta as { parrafos?: unknown }).parrafos : undefined;
  for (const p of Array.isArray(crudos) ? crudos : []) {
    if (!p || typeof p !== 'object') continue;
    const o = p as Record<string, unknown>;
    const texto = txt(o.texto);
    if (!texto) continue;
    const citas = [...new Set((Array.isArray(o.citas) ? o.citas : []).filter((c): c is number => typeof c === 'number' && vistos.has(c)))].sort((a, b) => a - b);
    parrafos.push({ texto, citas });
  }
  return { parrafos, fuentes };
}

export const AVISO_PARCIAL = 'Tus clases lo explican en parte; lo demás es información general.';
export const AVISO_NINGUNA = 'Esto no viene en tus clases. Te contesto con información general: revísala antes de decidir.';
export const GUARDA_TXT = 'Guardamos tu pregunta sin tu nombre para mejorar las clases. No escribas datos personales.';

export type Vista = 'fuera_de_tema' | 'escrita' | 'clase';

/**
 * Qué enseñar con una respuesta: la línea amable (fuera de tema), la respuesta escrita, o la clase y su
 * minuto (el back de antes, o uno nuevo que no pudo escribir pero sí encontró la clase). «ninguna» sin
 * párrafos (el back de Ivenaccip/aws-media#262 manda `respuesta: null`, y ahí no gasta uso) enseña la
 * tarjeta de siempre: «No encontramos esto en las clases».
 */
export function vista(r: Respuesta): Vista {
  if (r.fuera_de_tema === true) return 'fuera_de_tema';
  const e = escrita(r);
  if (!e) return 'clase';
  if (e.parrafos.length) return 'escrita';
  return r.mejor || r.cobertura === 'ninguna' ? 'clase' : 'escrita';
}

/** Errores en los que «Intentar otra vez» no sirve hasta mañana. */
export const SIN_REINTENTO: ReadonlySet<string> = new Set(['demasiados_intentos', 'tope_diario']);

/** `guarda` si el back lo manda como booleano; si no, undefined (y la pantalla no dice nada de guardar). */
export const guardaDe = (x: { guarda?: unknown }): boolean | undefined => (typeof x.guarda === 'boolean' ? x.guarda : undefined);

/** Preguntas de ejemplo (las eligió el dueño, 24 dic 2026): tocarlas llena la caja, no la manda. */
export const EJEMPLOS: readonly string[] = [
  '¿Por qué en un chat muy largo la IA empieza a olvidar lo que le dije?',
  '¿Cómo programo que Claude me haga una tarea todos los días?',
  'Quiero que un bot conteste el WhatsApp de mi negocio, ¿por dónde empiezo?',
];

/** Lo que dice la pantalla mientras espera (la respuesta escrita puede tardar unos 25 s). */
export function textoEspera(segundos: number): string {
  if (segundos < 4) return 'Buscando en las clases…';
  if (segundos < 12) return 'Leyendo lo que dicen las clases…';
  return 'Escribiendo tu respuesta con lo que dicen las clases…';
}

/** «Te quedan 18 de 20 preguntas hoy.» */
export function textoCuenta(c: Cuenta): string {
  if (c.quedan <= 0) return `Ya usaste tus ${c.tope} preguntas de hoy. Se renuevan a la medianoche, hora de México.`;
  return c.quedan === 1 ? `Te queda 1 pregunta de ${c.tope} hoy.` : `Te quedan ${c.quedan} de ${c.tope} preguntas hoy.`;
}
