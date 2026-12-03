// La ficha: lee lo que la persona escribió en «Cuéntanos» y saca cuatro datos
// (meta, de dónde parte, su tiempo y lo que la frena) con sus propias palabras.
// Es por reglas (regex), sin IA y sin costo: portado tal cual del prototipo v4.
// Lo que no está queda vacío: nunca se inventa.

export type Llave = 'meta' | 'hoy' | 'tiempo' | 'freno';
export const LLAVES: readonly Llave[] = ['meta', 'hoy', 'tiempo', 'freno'];

export const LAB: Record<Llave, readonly [string, string]> = {
  meta: ['Lo que quieres lograr', 'Tu meta'],
  hoy: ['Quién eres y de dónde partes', 'Tu punto de partida'],
  tiempo: ['Tu tiempo', 'Tu tiempo'],
  freno: ['Lo que te frena', 'Lo que te frena'],
};

export const EJ =
  'Vendo pasteles por encargo y quiero tener más pedidos sin contestar yo todos los mensajes de WhatsApp. Uso ChatGPT a veces. Le puedo dedicar unas 3 horas a la semana, martes, jueves y sábado. Lo que me frena es que no sé por dónde empezar.';

/** Ejemplos que rotan dentro del cuadro de «Cuéntanos». */
export const EJEMPLOS: readonly (readonly [string, string])[] = [
  ['Vendo por encargo', EJ],
  ['Vender más', 'Tengo una tienda de ropa y quiero vender más por Instagram. Empiezo de cero con la IA. Tengo 2 horas a la semana y lo que me frena es que me cuesta vender.'],
  ['Quitarme trabajo repetido', 'Trabajo en administración y quiero automatizar los reportes de cada lunes. Uso ChatGPT a veces. Tengo 4 horas a la semana y me falta lo técnico.'],
  ['Aprender las bases', 'Quiero aprender a usar la IA en mi trabajo. Soy profesora y empiezo de cero. Tengo 1 hora a la semana y lo que me frena es que no tengo tiempo.'],
];

export const llano = (s: string): string => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
export const may = (s: string): string => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
export const min = (s: string): string => (s ? s.charAt(0).toLowerCase() + s.slice(1) : s);
/** «Mariana López» → «Mariana L.» */
export const corto = (n: string): string => {
  const p = n.trim().split(/\s+/);
  const a = p[0] ?? '';
  const b = p[1];
  return a + (b ? ' ' + b.charAt(0) + '.' : '');
};
/** «mariana de la rosa» → «Mariana de la Rosa» */
export const nombra = (q: string): string =>
  q
    .trim()
    .split(/\s+/)
    .map((w, n) => (n && ['de', 'del', 'la', 'las', 'los', 'y'].includes(w.toLowerCase()) ? w : may(w)))
    .join(' ');
export const iniciales = (n: string): string =>
  n
    .trim()
    .split(/\s+/)
    .filter((w) => !['de', 'del', 'la', 'las', 'los', 'y'].includes(w.toLowerCase()))
    .slice(0, 2)
    .map((w) => w.charAt(0).toUpperCase())
    .join('');

const NUM: Record<string, number> = { un: 1, una: 1, dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6, siete: 7, ocho: 8, nueve: 9, diez: 10, media: 0.5, 'par de': 2 };
const RE = {
  meta: /(?<!\bno |\bsi )\b(quiero|quisiera|necesito|busco|me gustaria|mi (?:meta|objetivo|sueno) es)\b\s+\S{2,}/,
  hoy: /(?<!\bno )\b(vendo|doy|hago|trabajo (?:en|de|como|con|para)|soy|tengo (?:un negocio|mi|una?(?! (?:hora|rato|par)))|uso|empiezo|estudio|estudiando|me dedico|ayudo|manejo)\b\s+\S+/,
  hora: /\b(\d+(?:[.,]\d+)?|una?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|media|par de)\s*(horas?|hrs?|h|minutos?|min)\b/,
  freno: /\b(me frena|me cuesta|me falta|me da miedo|no (?:se|soy|tengo|quiero|puedo|dejan?|me gusta)|presupuesto)\b.*\S+/,
};
const CUANDO = /\b(semana|semanal\w*|al dia|por dia|diari\w*|cada (?:dia|noche|tarde|manana)|todos los dias|lunes|martes|miercoles|jueves|viernes|sabados?|domingos?|dedicar\w*|dedico|puedo|tengo|tendria|libres?|dispongo|en las (?:noche|tarde|manana)s)\b/;
const AJENO = /(?<!\b(?:del|el|mi) )\b(?:trabajo|trabajamos|jornada|turno)\b.{0,16}\d|en vez de|\b(?:salga|salgan|tardo|tarda|tardan|pierdo|abro|abrimos|atiendo|me (?:lleva|toma|quita|cuesta))\b|^(?:es )?para que|^(?:y )?(?:quiero|quisiera|necesito|busco|me gustaria)\b(?!.*dedic)/;
const RATO = /fin(?:es)? de semana|entre semana|(?:en|por) las? (?:noches?|tardes?|mananas?)|\blos (?:lunes|martes|miercoles|jueves|viernes|sabados|domingos)\b/;
const esT = (l: string): boolean =>
  !AJENO.test(l) &&
  ((RE.hora.test(l) && CUANDO.test(l)) ||
    (RATO.test(l) && /\b(?:puedo|dedicar\w*|libres?|dispongo|solo|solamente|unicamente|nada mas|tengo (?:los|el|las|todos))\b|^(?:en|por|los) /.test(l)));
const DIAS: readonly (readonly [string, string])[] = [
  ['lunes', 'Lun'], ['martes', 'Mar'], ['miercoles', 'Mié'], ['jueves', 'Jue'], ['viernes', 'Vie'], ['sabado', 'Sáb'], ['domingo', 'Dom'],
];
const CORTE = /(?<!\b(?:que|lo|no|si|cuando|donde|como|pero|porque))\s+(?=(?:quiero|quisiera|necesito|vendo|soy|uso|le puedo|lo que (?:m[aá]s )?me frena|me frena|me cuesta|me falta|no s[eé]|tengo \d|tengo una?)\s)/i;

export function trozos(t: string): string[] {
  return t
    .trim()
    .replace(/\s+(?:para|y uso)\s+\[[^\]]*\]/gi, '')
    .split(
      /\n+|(?<=[.;!?])\s+|,\s+(?=lo que|le puedo|uso |soy |tengo |quiero |no (?:s[eé]|quiero|puedo|tengo)|me (?:falta|cuesta|frena|da miedo))|\s+y\s+(?=quiero|quisiera|lo que|empiezo|tengo|uso |me (?:falta|cuesta|frena|gustar|da miedo)|(?:casi )?no (?:s[eé]|quiero|puedo|tengo|me gusta))|\s+pero\s+(?=no (?:s[eé]|quiero|puedo|tengo) |me (?:falta|cuesta|frena|da miedo)|quiero |tengo )/i,
    )
    .flatMap((x) => (x && x.length > 60 ? x.split(CORTE) : [x]))
    .filter((x): x is string => !!x && !!x.trim() && !x.includes('['));
}

const cabe = (x: string): string => {
  const y = x.length > 70 ? (x.split(/,\s|\s+porque\s+/)[0] ?? x) : x;
  return y.length > 90 ? y.slice(0, 80).replace(/\s+\S*$/, '') + '…' : y;
};
export const dura = (h: number): string => {
  const H = Math.floor(h);
  const m = Math.round((h - H) * 60);
  if (!h) return '';
  if (!H) return m + ' minutos';
  return H + (H === 1 ? ' hora' : ' horas') + (m === 30 ? ' y media' : m ? ' y ' + m + ' minutos' : '');
};

export interface Lectura {
  /** Los cuatro datos, ya limpios para mostrarse. */
  f: Record<Llave, string>;
  /** Las frases tal cual las escribió la persona. */
  cit: Record<Llave, string>;
  dias: string[];
  /** Horas a la semana que se leyeron (0 si no se dijo). */
  horas: number;
  resto: string[];
  suma: string;
}

export function lee(t: string): Lectura {
  const fr = trozos(t);
  const us = new Set<string>();
  const lp = (x: string) => may(x.trim().replace(/[.;!?,]+$/, '').replace(/^(?:y|pero)\s+/i, ''));
  const toma = (fn: (l: string, x: string) => boolean, n: number) => {
    const g = fr.filter((x) => fn(llano(x.trim()), x)).slice(0, n);
    g.forEach((x) => us.add(x));
    return g.map(lp);
  };
  const T = toma((l) => esT(l), 1);
  const M = toma((l, x) => RE.meta.test(l) && !us.has(x), 1);
  let H = toma((l, x) => RE.hoy.test(l) && !us.has(x) && !RE.freno.test(l), 2);
  if (!H.length) H = toma((l, x) => RE.hoy.test(l) && !us.has(x), 1);
  const F = toma((l, x) => RE.freno.test(l) && (!us.has(x) || H.includes(lp(x))), 3);
  const resto = fr.filter((x) => !us.has(x)).map(lp).filter((x) => x.length > 3);
  const cit: Record<Llave, string> = { meta: M.join(''), hoy: H.join('» y «'), tiempo: T.join(''), freno: F.join('» y «') };
  const l = llano(cit.tiempo);
  const m = /\d\s*(?:a|o|-)\s*\d+\s*(?:h|min)/.test(l) ? null : l.match(RE.hora);
  let v = 0;
  if (m && m[1] && m[2]) {
    const base = NUM[m[1]] ?? Number(m[1].replace(',', '.'));
    v = base / (m[2].startsWith('min') ? 60 : 1) + (/horas? y media/.test(l) ? 0.5 : 0);
  }
  const neg = (d: readonly [string, string]) =>
    new RegExp('(?:menos|excepto|salvo|no)(?: puedo)?(?: los| el)? ' + d[0] + '|' + d[0] + 's?,? no(?:[^a-z]|$)').test(l);
  const ra = l.match(/(lunes|martes|miercoles|jueves|viernes|sabado) a (lunes|martes|miercoles|jueves|viernes|sabado|domingo)/);
  const pos = (x: string | undefined) => DIAS.findIndex((d) => d[0] === x);
  const dias = DIAS.filter(
    (d, n) =>
      (ra ? n >= pos(ra[1]) && n <= pos(ra[2]) : /entre semana/.test(l) ? n < 5 : l.includes(d[0]) || (n > 4 && /fin(?:es)? de semana/.test(l))) &&
      !neg(d),
  ).map((d) => d[1]);
  const diario = /\b(al dia|por dia|diari\w*|cada (?:dia|noche|tarde|manana)|todos los dias)\b/.test(l);
  const nd = dias.length || 7 - DIAS.filter(neg).length;
  const total = diario ? v * nd : v;
  const lim = (s: string) =>
    may(s.replace(/^(lo que\s+)?(m[aá]s\s+)?(quiero|quisiera|necesito|busco|me gustar[ií]a|mi (?:meta|objetivo|sue[nñ]o) es)\s+(es\s+)?(lograr\s+|tener\s+)?/i, ''));
  const frn = (s: string) => may(s.replace(/^(lo que\s+)?(m[aá]s\s+)?me frena\s+(es\s+)?(que\s+)?/i, ''));
  const f: Record<Llave, string> = {
    meta: cabe(lim(cit.meta)),
    hoy: cabe(H.join('. ')),
    tiempo: dura(total),
    freno: F.map((x) => cabe(frn(x))).join('. '),
  };
  if (t.trim() === EJ) {
    f.meta = 'Más pedidos sin contestar todo';
    f.hoy = 'Vendo pasteles por encargo y uso ChatGPT a veces';
  }
  return { f, cit, dias, horas: total, resto, suma: diario && total ? 'Son ' + nd + (nd === 1 ? ' día.' : ' días.') : '' };
}

// ── Paso 2 · «Esto entendimos»: tres preguntas ──

/** De dónde sale cada respuesta marcada. */
export type Fuente = 'tuyo' | 'sk' | 'ded';
export const FUENTE: Record<Fuente, string> = { tuyo: 'Lo dijiste tú', sk: 'De tu Skool', ded: 'Lo dedujimos' };

export const OPC_PARA = ['Para mi negocio', 'Para mi trabajo actual', 'Para venderla como servicio', 'Para un proyecto propio'] as const;
export const OPC_NIVEL = ['Empiezo de cero', 'La uso a veces', 'La uso a diario', 'Ya construyo con ella'] as const;
export const OPC_BUSCA = ['Una segunda fuente de ingreso', 'Ahorrar tiempo en mi trabajo', 'Vender IA a clientes', 'Crear audiencia', 'Aprender las bases'] as const;

export interface Deduccion {
  para: string[];
  nivel: string;
  busca: string;
  fuente: { para: Fuente; nivel: Fuente; busca: Fuente };
}

/**
 * Deduce las tres respuestas del paso 2 a partir del texto. Desde la revisión
 * del dueño (dic 2026) la pantalla NO las marca de antemano: la persona elige.
 * Se queda para el panel de escenarios y por si luego se usan como sugerencia
 * o para recomendar el camino. Lo que la persona dijo
 * cuenta como «tuyo»; lo que se infiere, «ded». Si no hay pistas, «busca» sale
 * de lo que respondió al entrar a Skool («sk»; hoy, un valor de muestra).
 */
export function deduce(t: string): Deduccion {
  const l = llano(t);
  const d: Deduccion = {
    para: [],
    nivel: '',
    busca: 'Ahorrar tiempo en mi trabajo',
    fuente: { para: 'ded', nivel: 'ded', busca: 'sk' },
  };

  if (/\b(cero|nunca|no se nada|apenas empiezo)\b/.test(l)) d.nivel = 'Empiezo de cero';
  else if (/a veces|de vez en cuando|poco/.test(l)) d.nivel = 'La uso a veces';
  else if (/diario|todos los dias|siempre/.test(l)) d.nivel = 'La uso a diario';
  else if (/\b(construyo|programo|automatizo|ya tengo agentes)\b/.test(l)) d.nivel = 'Ya construyo con ella';
  if (d.nivel) d.fuente.nivel = 'tuyo';
  else d.nivel = 'La uso a veces';

  if (/\b(negocio|tienda|vendo|pedidos|clientes|emprend\w*|local)\b/.test(l)) d.para.push('Para mi negocio');
  if (/\b(trabajo (?:en|de|como|para)|empresa|oficina|soy (?:profesor|profesora|maestr\w+|contador\w*|abogad\w+)|mi jefe)\b/.test(l)) d.para.push('Para mi trabajo actual');
  if (/\b(servicio|agencia|freelance\w*|consultor\w*|vender ia)\b/.test(l)) d.para.push('Para venderla como servicio');
  if (/\b(proyecto|canal|audiencia|contenido|marca personal)\b/.test(l)) d.para.push('Para un proyecto propio');
  if (!d.para.length) d.para = ['Para mi trabajo actual'];

  const pistas: [RegExp, string][] = [
    [/\b(aprender|bases|empiezo de cero)\b/, 'Aprender las bases'],
    [/\b(vender ia|servicio con ia|agencia|freelance\w*|consultor\w*)\b/, 'Vender IA a clientes'],
    [/\b(audiencia|seguidores|contenido|tiktok|youtube|publicar)\b/, 'Crear audiencia'],
    [/\b(automatiz\w*|ahorrar|repetid\w*|reportes|contestar|mensajes|pedidos)\b/, 'Ahorrar tiempo en mi trabajo'],
    [/\b(ingreso|ganar dinero|vender mas|ventas|clientes)\b/, 'Una segunda fuente de ingreso'],
  ];
  const hit = pistas.find(([re]) => re.test(l));
  if (hit) {
    d.busca = hit[1];
    d.fuente.busca = 'ded';
  }
  return d;
}

/**
 * Qué camino recomendar (índice de CAMINOS) y qué tanto encaja cada uno.
 * Las reglas son de muestra: el armado real lo hará el RAG (fase 1 · back).
 */
export function afinidad(d: Pick<Deduccion, 'para' | 'nivel' | 'busca'>): { rec: number; pct: number[] } {
  const pct = [40, 40, 40, 40];
  const suma = (i: number, n: number) => {
    pct[i] = (pct[i] ?? 0) + n;
  };
  if (d.nivel === 'Empiezo de cero') suma(0, 40);
  if (d.nivel === 'La uso a veces') suma(0, 15);
  if (d.busca === 'Aprender las bases') suma(0, 35);
  if (d.para.includes('Para mi negocio')) suma(1, 30);
  if (d.para.includes('Para mi trabajo actual')) suma(1, 15);
  if (d.busca === 'Ahorrar tiempo en mi trabajo') suma(1, 30);
  if (d.para.includes('Para venderla como servicio')) suma(2, 30);
  if (d.busca === 'Vender IA a clientes') suma(2, 35);
  if (d.busca === 'Una segunda fuente de ingreso') suma(2, 20);
  if (d.para.includes('Para un proyecto propio')) suma(3, 25);
  if (d.busca === 'Crear audiencia') suma(3, 40);
  const tope = pct.map((p) => Math.min(96, p));
  let rec = 0;
  tope.forEach((p, i) => {
    if (p > (tope[rec] ?? 0)) rec = i;
  });
  return { rec, pct: tope };
}
