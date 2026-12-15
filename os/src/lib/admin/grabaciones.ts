// Grabaciones (OS·69.1): las lecciones del Aula sobre `/api/admin/clases`, con el contrato v1 de docs/AULA-GRABACIONES.md (rama de
// «Fase 1 y RAG», G1). Una clase con `curso` es una LECCIÓN: se sube igual que una clase de R6 y después se manda a procesar
// (transcribir, resumir, «Pregúntale a la clase», Loom, publicar y redactar el post). Aquí no hay React: las llamadas nuevas, cómo
// se agrupa la lista y lo que se dice de cada cosa.
//
// · La pantalla NO llama a Loom, StickyHive, Pinecone ni AssemblyAI: crea la operación y lee su avance en la clase.
// · El costo lo calcula el servidor con tools/pricing.json. Aquí solo se escribe («$0.31 dólares», nunca «centavos»); lo que no tiene
//   tarifa se dice «sin precio confirmado», nunca un cero.
// · El resumen y la liga de Loom los escribe el flujo: aquí se leen, no se piden.
import { ErrorApi, codigoDe, largo, ligaSegura, pedirApi, type CambiosClase, type Clase, type Familia, type LimitesClases, type NuevaClase } from './clases';

export type { Familia };

// ---------------------------------------------------------------------------
// Lo que llega del servidor (además de la clase)

/** Una partida del costo. `usd: null` = no tiene tarifa en tools/pricing.json. */
export interface Partida {
  concepto: string;
  usd: number | null;
}

export interface Costo {
  estimado_usd: number;
  partidas: Partida[];
  sin_precio: string[];
}

/** La respuesta del ensayo de «Procesar»: no cambia nada, solo dice cuánto costaría. */
export interface Ensayo {
  clase: Clase;
  costo: Costo;
  /** Es un reintento: sigue desde el paso que falló y no vuelve a pagar lo hecho. */
  reintento?: boolean;
}

/** Una línea del historial de una lección. El correo y el nombre los pone el servidor para la pantalla, nunca para el log. */
export interface Movimiento {
  accion: string;
  en: string | null;
  por?: string | null;
  por_correo?: string | null;
  por_nombre?: string | null;
  costo_usd?: number | null;
  nueva?: string | null;
  /** En `fallo`: el paso que falló. */
  paso?: string | null;
}

export interface Detalle {
  clase: Clase;
  historial: Movimiento[];
}

// ---------------------------------------------------------------------------
// Las rutas nuevas (todas bajo /api/admin/clases)

const ruta = (id: string, sufijo = '') => `/api/admin/clases/${encodeURIComponent(id)}${sufijo}`;

export const verLeccion = (id: string, senal?: AbortSignal) => pedirApi<Detalle>(ruta(id), senal ? { senal } : {});

/** El ensayo: el costo de procesar, sin cambiar nada. */
export const ensayarProceso = (id: string) => pedirApi<Ensayo>(ruta(id, '/procesar'), { cuerpo: { confirmar: false } });

/** Procesar de verdad, con el costo que la persona vio. Si cambió, el servidor contesta 409 `costo_cambio` con el nuevo. */
export const procesarLeccion = (id: string, costoVistoUsd: number) =>
  pedirApi<{ clase: Clase }>(ruta(id, '/procesar'), {
    cuerpo: { confirmar: true, costo_visto_usd: costoVistoUsd },
  }).then((r) => r.clase);

/** Publica el post con ESTE texto (el que la persona leyó y quizá editó). */
export const aprobarPost = (id: string, texto: string) => pedirApi<{ clase: Clase }>(ruta(id, '/aprobar'), { cuerpo: { texto } }).then((r) => r.clase);

export const omitirPost = (id: string) =>
  pedirApi<{ clase: Clase }>(ruta(id, '/aprobar'), {
    cuerpo: { omitir: true },
  }).then((r) => r.clase);

/** Crea la lección NUEVA (en borrador, mismo curso y lugar) que sustituirá a esta. La vieja sigue en línea hasta el cambio. */
export const sustituirLeccion = (id: string, clave: string) =>
  pedirApi<{ clase: Clase }>(ruta(id, '/sustituir'), {
    cuerpo: { clave },
  }).then((r) => r.clase);

/** Confirmación fuerte: el título exacto. Sale de «Pregúntale a la clase» al momento. */
export const retirarLeccion = (id: string, titulo: string) => pedirApi<{ clase: Clase }>(ruta(id, '/retirar'), { cuerpo: { titulo } }).then((r) => r.clase);

/** El costo nuevo que trae un 409 `costo_cambio`, o null. */
export function costoDelError(e: unknown): Costo | null {
  if (codigoDe(e) !== 'costo_cambio' || !(e instanceof ErrorApi)) return null;
  const c = (e.detalle as { costo?: unknown }).costo;
  if (!c || typeof c !== 'object' || typeof (c as Costo).estimado_usd !== 'number') return null;
  return c as Costo;
}

/** El id de la lección que ya está sustituyendo a esta (409 `ya_se_sustituye`), o null. */
export function sustitutaDelError(e: unknown): string | null {
  if (codigoDe(e) !== 'ya_se_sustituye' || !(e instanceof ErrorApi)) return null;
  const s = (e.detalle as { sustituta?: unknown }).sustituta;
  return typeof s === 'string' ? s : null;
}

// ---------------------------------------------------------------------------
// Qué es cada clase

export const esLeccion = (c: Clase) => Boolean(c.curso);

const archivada = (c: Clase) => Boolean(c.archivada_en);

/** Retirada: estuvo publicada y se quitó con «Retirar» (queda archivada, con la operación de retiro). */
export const estaRetirada = (c: Clase) => archivada(c) && c.operacion?.tipo === 'retirar';

/** En línea: lista, publicada y viva. Desde aquí sale en «Pregúntale a la clase». */
export const enLinea = (c: Clase) => c.estado === 'lista' && c.publicada && !archivada(c);

/** El post espera algo de la persona: leerlo y aprobarlo u omitirlo. */
export const postPorAprobar = (c: Clase) => c.post?.estado === 'por_aprobar';

/** El catálogo trajo una liga de Skool de relleno («…/POR-LLENAR-…»): no es un enlace, es lo que falta llenar. */
const DE_RELLENO = /POR-LLENAR/i;

/**
 * En las importadas del catálogo (origen «liga»), `liga` es la de Skool… salvo cuando la lección ya tenía Loom: ahí G2 guarda en
 * `liga` la misma URL de Loom. No es de Skool, ni de relleno: cuenta como que falta.
 */
const ligaDeSkool = (c: Clase): string | null =>
  c.liga && !DE_RELLENO.test(c.liga) && c.liga !== c.loom?.url ? c.liga : null;

/** La liga de la lección en Skool, solo si es real y https: la de su página en el Aula (G4) o, en las importadas, la del catálogo.
 *  Una página despublicada ya no la ven los miembros: no se ofrece. */
export const ligaSkool = (c: Clase) => {
  if (c.aula?.url && c.aula.estado !== 'despublicada') return ligaSegura(c.aula.url);
  const l = ligaDeSkool(c);
  return l ? ligaSegura(l) : null;
};

/** Lo que la tarjeta dice del Aula de Skool (G4), o null si no hay nada que decir. */
export function lineaDelAula(c: Clase): string | null {
  const a = c.aula;
  if (a?.pagina || a?.url) {
    if (a.estado === 'borrador') return c.estado === 'procesando' ? 'En el Aula de Skool como borrador: se publica al terminar.' : 'En el Aula de Skool sigue como borrador: los miembros todavía no la ven.';
    return null;
  }
  // subida aquí y en línea, pero de antes de G4: el OS no creó su página en el Aula
  if (c.origen === 'archivo' && enLinea(c) && !ligaDeSkool(c)) return 'No está en el Aula de Skool: se publicó antes de que el OS la subiera allá. Agrégala a mano en Skool.';
  return null;
}

/** Una lección importada cuya liga de Skool falta (vacía, de relleno o la misma de Loom). */
export const faltaLigaSkool = (c: Clase) => c.origen === 'liga' && !ligaDeSkool(c);

export type TonoLeccion = 'neutro' | 'subiendo' | 'listo' | 'falla' | 'atender';

export interface EstadoLeccion {
  texto: string;
  tono: TonoLeccion;
  /** Espera algo del admin (subir, procesar, reintentar, aprobar el post). */
  atender: boolean;
}

export function estadoLeccion(c: Clase): EstadoLeccion {
  if (estaRetirada(c)) return { texto: 'Retirada', tono: 'neutro', atender: false };
  if (archivada(c)) return { texto: 'Archivada', tono: 'neutro', atender: false };
  switch (c.estado) {
    case 'borrador':
      return { texto: 'Falta el video', tono: 'atender', atender: true };
    case 'subiendo':
      return { texto: 'Subiendo', tono: 'subiendo', atender: false };
    case 'subido':
      return c.duracion_s
        ? { texto: 'Lista para procesar', tono: 'atender', atender: true }
        : { texto: 'Falta medir el video', tono: 'atender', atender: true };
    case 'procesando': {
      const paso = c.paso ?? null;
      return {
        texto: paso ? `Procesando · ${etiquetaPaso(paso)}` : 'Procesando',
        tono: 'subiendo',
        atender: false,
      };
    }
    case 'error':
      return { texto: 'Falló', tono: 'falla', atender: true };
    case 'lista': {
      if (!c.publicada) return { texto: 'Sin publicar', tono: 'neutro', atender: false };
      const post = c.post?.estado;
      if (post === 'por_aprobar')
        return {
          texto: 'En línea · revisa el post',
          tono: 'atender',
          atender: true,
        };
      if (post === 'publicando')
        return {
          texto: 'En línea · publicando el post',
          tono: 'subiendo',
          atender: false,
        };
      if (post === 'error')
        return {
          texto: 'En línea · falló el post',
          tono: 'falla',
          atender: true,
        };
      if (post === 'sin_redactar')
        return {
          texto: 'En línea · falta el post',
          tono: 'subiendo',
          atender: false,
        };
      return { texto: 'En línea', tono: 'listo', atender: false };
    }
    default:
      // un estado que esta pantalla no conoce se pinta tal cual (como texto)
      return { texto: c.estado, tono: 'neutro', atender: false };
  }
}

// ---------------------------------------------------------------------------
// Los pasos del flujo

const PASOS: Record<string, string> = {
  transcribir: 'Transcribir',
  trocear: 'Partir en trozos',
  resumir: 'Resumir',
  subir_rag: 'Subir a «Pregúntale a la clase»',
  subir_loom: 'Subir a Loom',
  subir_aula: 'Subir al Aula de Skool',
  publicar: 'Publicar la lección',
  redactar_post: 'Redactar el post',
  publicar_post: 'Publicar el post',
  cambio: 'Cambiar la vieja por la nueva',
  retirar_loom: 'Retirar de Loom',
  retirar_aula: 'Despublicar del Aula',
  borrar_post: 'Borrar el post',
  borrar_rag: 'Quitar de «Pregúntale a la clase»',
  ocultar: 'Ocultar',
};

export const etiquetaPaso = (paso: string) => PASOS[paso] ?? paso;

const ESTADOS_PASO: Record<string, string> = {
  pendiente: 'Pendiente',
  en_curso: 'En curso',
  hecho: 'Hecho',
  error: 'Falló',
  omitido: 'No aplica',
};

export const etiquetaEstadoPaso = (estado: string) => ESTADOS_PASO[estado] ?? estado;

const duracion = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};

/** Cuánto tardó un paso («3 min») o cuánto lleva el que está en curso («lleva 3 min»); '' sin fechas (G3 las escribe). */
export function tiempoDePaso(p: { estado: string; inicio?: string | null; fin?: string | null }, ahora: number = Date.now()): string {
  const ini = p.inicio ? Date.parse(p.inicio) : NaN;
  if (Number.isNaN(ini)) return '';
  const fin = p.fin ? Date.parse(p.fin) : NaN;
  if (!Number.isNaN(fin)) return duracion(fin - ini);
  return p.estado === 'en_curso' ? `lleva ${duracion(ahora - ini)}` : '';
}

/** El paso que falló de la última operación, o null. */
export const pasoFallido = (c: Clase) => c.operacion?.pasos.find((p) => p.estado === 'error') ?? null;

/** Los topes del post, los mismos que el servidor: `POST_MAX` (pipeline/grabaciones.py) y `TITULO_MAX` (pipeline/aula_stickyhive.py). */
export const POST_MAX = 3000;
export const TITULO_POST_MAX = 200;

/** El post en sus tres partes, como lo arma el worker: la primera línea es el título en Skool, lo demás el cuerpo, y la liga del
 *  video (una línea sola al final) hace que Skool muestre el video. */
export interface PartesPost {
  titulo: string;
  cuerpo: string;
  liga: string;
}

const SOLO_LIGA = /^https?:\/\/\S+$/i;

export function partirPost(texto: string): PartesPost {
  const lineas = texto.replace(/\r\n/g, '\n').trim().split('\n');
  const titulo = (lineas.shift() ?? '').trim();
  let liga = '';
  const ultima = lineas.length ? lineas[lineas.length - 1]!.trim() : '';
  if (SOLO_LIGA.test(ultima)) {
    liga = ultima;
    lineas.pop();
  }
  return { titulo, cuerpo: lineas.join('\n').trim(), liga };
}

/** De vuelta a un solo texto, separado como lo espera el worker (`partir`: primera línea = título). */
export function unirPost(p: PartesPost, conLiga: boolean): string {
  const titulo = p.titulo.replace(/\s+/g, ' ').trim();
  return [titulo, p.cuerpo.trim(), conLiga ? p.liga.trim() : ''].filter(Boolean).join('\n\n');
}

/** Qué le falta al post antes de aprobarlo, o null si se puede mandar. */
export function faltaEnPost(p: PartesPost, conLiga: boolean): string | null {
  const titulo = p.titulo.replace(/\s+/g, ' ').trim();
  if (!titulo) return 'Escribe el título del post o elige «No publicar post».';
  if (titulo.length > TITULO_POST_MAX) return `El título va hasta ${TITULO_POST_MAX} caracteres.`;
  if (unirPost(p, conLiga).length > POST_MAX) return `El post va hasta ${POST_MAX} caracteres: acórtalo.`;
  return null;
}

/** Por qué no salió el post: el texto fijo del paso que falló, o uno general. Volver a aprobarlo todavía no tiene ruta. */
export function textoPostConError(c: Clase): string {
  const paso = c.operacion?.pasos.find((p) => p.paso === 'publicar_post' && p.estado === 'error');
  const por = paso?.error?.trim();
  return `El post no se pudo publicar${por ? `: ${por.replace(/\.$/, '')}` : ''}. Todavía no se puede reintentar desde aquí; si hace falta, publícalo a mano en Skool.`;
}

/** Lo que una lección retirada tiene que decir de su retiro (G3): en curso, qué falló, o qué quedó por hacer a mano en Loom. */
export function avisosDeRetiro(c: Clase): { texto: string; error: boolean }[] {
  const avisos: { texto: string; error: boolean }[] = [];
  const op = c.operacion;
  if (op?.tipo === 'retirar') {
    const falla = op.pasos.find((p) => p.estado === 'error');
    if (op.estado === 'error' || falla) {
      const por = falla?.error?.trim();
      avisos.push({
        texto: `El retiro falló${falla ? ` en «${etiquetaPaso(falla.paso)}»` : ''}${por ? `: ${por.replace(/\.$/, '')}` : ''}. Todavía no se puede reintentar desde aquí; termínalo a mano.`,
        error: true,
      });
    } else if (op.estado !== 'hecha') {
      avisos.push({ texto: 'Se está quitando de «Pregúntale a la clase», de Skool y de Loom.', error: false });
    }
  }
  if (op?.tipo === 'retirar' && op.pasos.some((p) => p.paso === 'retirar_aula' && p.estado === 'omitido'))
    avisos.push({ texto: 'El OS no la subió al Aula de Skool: si está ahí, despublícala a mano.', error: false });
  if (c.loom?.mover_pendiente)
    avisos.push({ texto: 'Su video quedó privado en Loom, pero no se pudo mover a la carpeta «Retiradas»: muévelo a mano.', error: false });
  return avisos;
}

/** Restaurar una retirada no vuelve público su video de Loom (G3b) ni la vuelve a publicar en el Aula de Skool (G4). */
export const textoAlRestaurar = (c: Clase) =>
  `Si la restauras vuelve sin publicar: hay que procesarla otra vez.${c.loom?.retirada ? ' Su video de Loom sigue privado: hazlo público a mano.' : ''}${
    c.aula?.estado === 'despublicada' ? ' En el Aula de Skool sigue despublicada: publícala a mano.' : ''
  }`;

// ---------------------------------------------------------------------------
// El costo, en dólares

/** «$0.31 dólares» · «$0.004 dólares» · «$1.25 dólares». Nunca «centavos». */
export function dolares(usd: number): string {
  const n = Math.max(0, usd);
  const texto = n === 0 ? '0.00' : n < 0.01 ? n.toFixed(3) : n.toFixed(2);
  return `$${texto} dólares`;
}

const PROVEEDORES: Record<string, string> = {
  pinecone: 'Pinecone',
  stickyhive: 'StickyHive',
  resumir: 'el resumen',
  transcribir: 'la transcripción',
};

const nombre = (x: string) => PROVEEDORES[x] ?? x;

/** «Pinecone y StickyHive» · «Pinecone, StickyHive y el resumen». */
export function enLista(cosas: string[]): string {
  const n = cosas.map(nombre);
  if (n.length <= 1) return n.join('');
  return `${n.slice(0, -1).join(', ')} y ${n[n.length - 1]}`;
}

const PARTIDAS: Record<string, string> = {
  transcribir: 'Transcribir (AssemblyAI)',
  resumir: 'Resumir',
  pinecone: 'Guardar en «Pregúntale a la clase» (Pinecone)',
  stickyhive: 'Publicar el post (StickyHive)',
};

/** Un concepto que no está en la lista se nombra como su paso («subir_loom» → «Subir a Loom»), nunca con la clave. */
export const etiquetaPartida = (concepto: string) => PARTIDAS[concepto] ?? PASOS[concepto] ?? concepto;

/** Lo que dice la línea de una partida: su monto, «sin costo» o «sin precio confirmado». */
export const montoPartida = (p: Partida) => (p.usd === null ? 'sin precio confirmado' : p.usd === 0 ? 'sin costo' : dolares(p.usd));

// ---------------------------------------------------------------------------
// La lista, agrupada familia → curso → lección

export interface GrupoCurso {
  curso: string;
  lecciones: Clase[];
  /** Cuántas esperan algo del admin. */
  atender: number;
  /** Cuántas importadas no tienen todavía su liga de Skool. */
  sinSkool: number;
}

export interface GrupoFamilia {
  /** null = los cursos de lecciones que no están en la lista de familias. */
  familia: string | null;
  cursos: GrupoCurso[];
}

const porLugar = (a: Clase, b: Clase) => a.numero - b.numero || a.creado.localeCompare(b.creado);

/**
 * Las lecciones vivas agrupadas en el orden de `familias`; cada curso de la lista sale aunque no tenga lecciones todavía. Una
 * lección cuyo curso no está en la lista va al final, en «Sin familia» (no se esconde). Las clases sin curso (R6) no entran.
 */
export function agrupar(clases: Clase[], familias: Familia[]): GrupoFamilia[] {
  const porCurso = new Map<string, Clase[]>();
  for (const c of clases) {
    if (!c.curso) continue;
    const l = porCurso.get(c.curso);
    if (l) l.push(c);
    else porCurso.set(c.curso, [c]);
  }
  const grupo = (curso: string): GrupoCurso => {
    const lecciones = (porCurso.get(curso) ?? []).sort(porLugar);
    porCurso.delete(curso);
    return {
      curso,
      lecciones,
      atender: lecciones.filter((c) => estadoLeccion(c).atender).length,
      sinSkool: lecciones.filter(faltaLigaSkool).length,
    };
  };
  const salida: GrupoFamilia[] = familias.map((f) => ({
    familia: f.nombre,
    cursos: f.cursos.map(grupo),
  }));
  const huerfanos = [...porCurso.keys()].sort((a, b) => a.localeCompare(b, 'es'));
  if (huerfanos.length) salida.push({ familia: null, cursos: huerfanos.map(grupo) });
  return salida;
}

/** El lugar que sigue en un curso: uno más que el mayor (o el mínimo, si no tiene). */
export function lugarSiguiente(clases: Clase[], curso: string, l: LimitesClases): string {
  const min = l.numero_min ?? 1;
  const mayor = clases.filter((c) => c.curso === curso).reduce((m, c) => Math.max(m, c.numero), min - 1);
  const n = mayor + 1;
  return l.numero_max !== undefined && n > l.numero_max ? '' : String(n);
}

/** Los límites para subir una GRABACIÓN: el tope baja a lo que acepta Loom (4 GB) si el servidor lo dice. */
export const limitesGrabacion = (l: LimitesClases): LimitesClases =>
  l.max_bytes_grabacion ? { ...l, max_bytes: Math.min(l.max_bytes, l.max_bytes_grabacion) } : l;

// ---------------------------------------------------------------------------
// El alta de una lección

export interface CamposLeccion {
  familia: string;
  curso: string;
  titulo: string;
  lugar: string;
  /** G4: la carpeta del Aula, solo si el curso la elige al subir. `''` = la raíz del curso. */
  seccion?: string;
}

export type ErroresLeccion = Partial<Record<keyof CamposLeccion | 'archivo', string>>;

/** Lo mínimo antes de molestar al servidor; el servidor vuelve a revisar y manda. */
export function validarLeccion(c: CamposLeccion, l: LimitesClases, hayArchivo: boolean): ErroresLeccion {
  const e: ErroresLeccion = {};
  if (!c.curso) e.curso = 'Elige el curso de la lección.';
  if (!c.titulo.trim()) e.titulo = 'Escribe el título de la lección.';
  const n = c.lugar.trim();
  const min = l.numero_min ?? 1;
  const max = l.numero_max;
  if (!/^\d+$/.test(n)) e.lugar = 'Escribe el lugar en el curso: un número entero, como 5.';
  else if (Number(n) < min || (max !== undefined && Number(n) > max))
    e.lugar = max !== undefined ? `El lugar va de ${min} a ${max}.` : `El lugar empieza en ${min}.`;
  if (!hayArchivo) e.archivo = 'Elige el video de la lección.';
  return e;
}

export const cuerpoLeccion = (c: CamposLeccion, clave: string): NuevaClase => ({
  clave,
  numero: Number(c.lugar.trim()),
  titulo: c.titulo.trim(),
  origen: 'archivo',
  curso: c.curso,
  ...(c.seccion !== undefined ? { seccion: c.seccion || null } : {}),
});

/** El campo del alta al que pertenece cada error del servidor. */
export const CAMPO_DEL_ERROR_LECCION: Record<string, keyof CamposLeccion> = {
  numero_invalido: 'lugar',
  numero_repetido: 'lugar',
  titulo_invalido: 'titulo',
  curso_invalido: 'curso',
  seccion_invalida: 'seccion',
};

// ---------------------------------------------------------------------------
// Un curso nuevo, y si hace falta su familia (POST /api/admin/clases/familias, de «Fase 1 y RAG»). La ruta es idempotente: si el
// curso ya está en esa familia contesta igual. Si la familia no existe, la crea al final de la lista. No toca Loom: la carpeta del
// curso se crea al procesar su primera lección.

/** El nombre de un curso o de una familia va de 1 a 80 caracteres (el servidor manda `nombre_invalido` si no). */
export const CURSO_MAX = 80;

const limpio = (s: string) => s.normalize('NFC').trim().replace(/\s+/g, ' ');
const mismo = (a: string, b: string) => limpio(a).toLocaleLowerCase('es') === limpio(b).toLocaleLowerCase('es');

export type RevisionCurso = { error: string } | { existe: string } | { nombre: string };

/**
 * Antes de pedirlo: si ya existe en ESTA familia, se elige ese (nada que crear); si está en otra, no se puede (un curso es de una
 * sola familia). El servidor vuelve a revisar y manda.
 */
export function revisarCursoNuevo(nombre: string, familia: string, familias: Familia[]): RevisionCurso {
  const n = limpio(nombre);
  if (!n) return { error: 'Escribe el nombre del curso nuevo.' };
  if (largo(n) > CURSO_MAX) return { error: `El nombre va hasta ${CURSO_MAX} caracteres.` };
  for (const f of familias) {
    const ya = f.cursos.find((c) => mismo(c, n));
    if (!ya) continue;
    if (mismo(f.nombre, familia)) return { existe: ya };
    return { error: `«${ya}» ya es un curso de la familia «${f.nombre}».` };
  }
  return { nombre: n };
}

/** El nombre de una familia nueva: si ya existe (sin distinguir mayúsculas ni espacios), se usa esa. */
export function revisarFamiliaNueva(nombre: string, familias: Familia[]): RevisionCurso {
  const n = limpio(nombre);
  if (!n) return { error: 'Escribe el nombre de la familia nueva.' };
  if (largo(n) > CURSO_MAX) return { error: `El nombre va hasta ${CURSO_MAX} caracteres.` };
  const ya = familias.find((f) => mismo(f.nombre, n));
  return ya ? { existe: ya.nombre } : { nombre: n };
}

export const SIN_RUTA_CURSO = 'Crear cursos desde aquí todavía no está disponible. Elige uno de la lista.';

/** Agrega el curso a la familia y devuelve la lista nueva. Si el servidor todavía no tiene la ruta, lo dice en palabras. */
export async function agregarCurso(familia: string, curso: string): Promise<Familia[]> {
  try {
    const r = await pedirApi<{ familias: Familia[] }>('/api/admin/clases/familias', { cuerpo: { familia, curso } });
    return r.familias;
  } catch (e) {
    if (e instanceof ErrorApi && (e.estado === 404 || e.estado === 405) && !codigoDe(e)) throw new Error(SIN_RUTA_CURSO);
    throw e;
  }
}

/** Los errores de la ruta de cursos van al campo del nombre. */
export const ERRORES_DE_CURSO = new Set(['nombre_invalido', 'curso_en_otra_familia']);

// ---------------------------------------------------------------------------
// El historial

const ACCIONES: Record<string, string> = {
  importar: 'Se importó del catálogo',
  ligar_loom: 'Se ligó su video de Loom',
  procesar: 'Mandó a procesar',
  reintentar: 'Reintentó el proceso',
  aprobar_post: 'Aprobó el post',
  omitir_post: 'Omitió el post',
  sustituir: 'Empezó a sustituirla',
  retirar: 'La retiró',
  procesada: 'Terminó de procesarse',
  retirada: 'Terminó de retirarse',
  fallo: 'Falló',
};

/** Al mandar a procesar el historial guarda lo estimado; al terminar (`procesada`, `retirada`, `fallo`), lo que costó de verdad. */
const ESTIMADO = new Set(['procesar', 'reintentar']);
const TERMINADAS = new Set(['procesada', 'retirada', 'fallo']);

export function lineaDeMovimiento(m: Movimiento): string {
  const que = m.accion === 'fallo' && m.paso ? `Falló en «${etiquetaPaso(m.paso)}»` : (ACCIONES[m.accion] ?? m.accion);
  if (typeof m.costo_usd !== 'number') return que;
  if (ESTIMADO.has(m.accion)) return `${que} (estimado: ${dolares(m.costo_usd)})`;
  if (TERMINADAS.has(m.accion)) return `${que} (costó ${dolares(m.costo_usd)})`;
  return `${que} (${dolares(m.costo_usd)})`;
}

/** «Ana Ruiz (ana@…)» · el correo solo · el nombre solo · «un admin» · '' si nadie (lo hizo una herramienta, como el import).
 *  Lo que anota el worker al cerrar (`procesada`, `retirada`, `fallo`) lleva en `por` al admin que mandó la operación. */
export function quienHizo(m: Movimiento): string {
  const n = m.por_nombre?.trim();
  const c = m.por_correo?.trim();
  if (n && c) return `${n} (${c})`;
  return n || c || (m.por ? 'un admin' : '');
}

const FECHA_HORA = new Intl.DateTimeFormat('es-MX', {
  dateStyle: 'medium',
  timeStyle: 'short',
});

/** «9 dic 2026, 14:03» en la hora de quien mira. */
export function fechaHora(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : FECHA_HORA.format(d);
}

// ---------------------------------------------------------------------------
// Editar una lección: título, lugar y (en las importadas) la liga de Skool

export interface CamposEdicion {
  titulo: string;
  lugar: string;
  liga: string;
}

export const camposEdicion = (c: Clase): CamposEdicion => ({
  titulo: c.titulo,
  lugar: String(c.numero),
  // la de relleno no se enseña: el campo queda vacío para pegar la buena
  liga: ligaDeSkool(c) ?? '',
});

export type ErroresEdicion = Partial<Record<keyof CamposEdicion, string>>;

export function validarEdicion(c: CamposEdicion, l: LimitesClases): ErroresEdicion {
  const e: ErroresEdicion = {};
  if (!c.titulo.trim()) e.titulo = 'Escribe el título de la lección.';
  const n = c.lugar.trim();
  const min = l.numero_min ?? 1;
  const max = l.numero_max;
  if (!/^\d+$/.test(n)) e.lugar = 'Escribe el lugar en el curso: un número entero, como 5.';
  else if (Number(n) < min || (max !== undefined && Number(n) > max))
    e.lugar = max !== undefined ? `El lugar va de ${min} a ${max}.` : `El lugar empieza en ${min}.`;
  const liga = c.liga.trim();
  if (liga && !liga.startsWith('https://')) e.liga = 'La liga de Skool empieza con https://';
  return e;
}

/** Solo lo que cambió. La liga solo se manda en una lección de origen «liga», y vacía no se manda (no se puede borrar). */
export function cambiosEdicion(antes: Clase, c: CamposEdicion): CambiosClase {
  const cambios: CambiosClase = {};
  const lugar = Number(c.lugar.trim());
  if (lugar !== antes.numero) cambios.numero = lugar;
  if (c.titulo.trim() !== antes.titulo) cambios.titulo = c.titulo.trim();
  const liga = c.liga.trim();
  if (antes.origen === 'liga' && liga && liga !== (antes.liga ?? '')) cambios.liga = liga;
  return cambios;
}

export const CAMPO_DEL_ERROR_EDICION: Record<string, keyof CamposEdicion> = {
  numero_invalido: 'lugar',
  numero_repetido: 'lugar',
  titulo_invalido: 'titulo',
  liga_invalida: 'liga',
};
