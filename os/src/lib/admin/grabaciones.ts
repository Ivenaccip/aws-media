// Grabaciones (OS·69.1): las lecciones del Aula sobre `/api/admin/clases`, con el contrato v1 de docs/AULA-GRABACIONES.md (rama de
// «Fase 1 y RAG», G1). Una clase con `curso` es una LECCIÓN: se sube igual que una clase de R6 y después se manda a procesar
// (transcribir, resumir, «Pregúntale a la clase», Loom, publicar y redactar el post). Aquí no hay React: las llamadas nuevas, cómo
// se agrupa la lista y lo que se dice de cada cosa.
//
// · La pantalla NO llama a Loom, StickyHive, Pinecone ni AssemblyAI: crea la operación y lee su avance en la clase.
// · El costo lo calcula el servidor con tools/pricing.json. Aquí solo se escribe («$0.31 dólares», nunca «centavos»); lo que no tiene
//   tarifa se dice «sin precio confirmado», nunca un cero.
// · El resumen y la liga de Loom los escribe el flujo: aquí se leen, no se piden.
import { ErrorApi, codigoDe, ligaSegura, pedirApi, type CambiosClase, type Clase, type Familia, type LimitesClases, type NuevaClase } from './clases';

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
 * La liga de la lección en Skool, solo si es real y https. En las lecciones importadas del catálogo (origen «liga»), `liga` ES la
 * de Skool; en las subidas aquí todavía no hay (llegará con el paso de Skool).
 */
export const ligaSkool = (c: Clase) => (c.liga && !DE_RELLENO.test(c.liga) ? ligaSegura(c.liga) : null);

/** Una lección importada cuya liga de Skool falta (vacía o de relleno). */
export const faltaLigaSkool = (c: Clase) => c.origen === 'liga' && (!c.liga || DE_RELLENO.test(c.liga));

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
  publicar: 'Publicar la lección',
  redactar_post: 'Redactar el post',
  publicar_post: 'Publicar el post',
  cambio: 'Cambiar la vieja por la nueva',
  retirar_loom: 'Retirar de Loom',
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

/** El nombre corto de un paso, para la fila horizontal de la tarjeta (el largo va en el título y para el lector de pantalla). */
const CORTOS: Record<string, string> = {
  transcribir: 'Transcribir',
  trocear: 'Trozos',
  resumir: 'Resumen',
  subir_rag: 'Pregúntale',
  subir_loom: 'Loom',
  publicar: 'Publicar clase',
  redactar_post: 'Post',
  publicar_post: 'Publicar post',
  cambio: 'Cambio',
  retirar_loom: 'Retirar de Loom',
  borrar_post: 'Borrar post',
  borrar_rag: 'Quitar de Pregúntale',
  ocultar: 'Ocultar',
};

export const etiquetaCortaPaso = (paso: string) => CORTOS[paso] ?? paso;

const EMOJIS: Record<string, string> = { hecho: '✅', en_curso: '⏳', error: '❌', pendiente: '⚪', omitido: '➖' };

/** El emoji del estado de un paso (decorativo: el estado también se dice en texto). */
export const emojiPaso = (estado: string) => EMOJIS[estado] ?? '•';

/** El paso que falló de la última operación, o null. */
export const pasoFallido = (c: Clase) => c.operacion?.pasos.find((p) => p.estado === 'error') ?? null;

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

export const etiquetaPartida = (concepto: string) => PARTIDAS[concepto] ?? concepto;

/** Lo que dice la línea de una partida: su monto, o «sin precio confirmado». */
export const montoPartida = (p: Partida) => (p.usd === null ? 'sin precio confirmado' : dolares(p.usd));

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
});

/** El campo del alta al que pertenece cada error del servidor. */
export const CAMPO_DEL_ERROR_LECCION: Record<string, keyof CamposLeccion> = {
  numero_invalido: 'lugar',
  numero_repetido: 'lugar',
  titulo_invalido: 'titulo',
  curso_invalido: 'curso',
};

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
};

export function lineaDeMovimiento(m: Movimiento): string {
  const que = ACCIONES[m.accion] ?? m.accion;
  return typeof m.costo_usd === 'number' ? `${que} (${dolares(m.costo_usd)})` : que;
}

/** «Ana Ruiz (ana@…)» · el correo solo · el nombre solo · «un admin» · '' si nadie (lo hizo una herramienta, como el import). */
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
  liga: c.liga && !DE_RELLENO.test(c.liga) ? c.liga : '',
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
