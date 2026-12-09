// Clases en el OS (R6 de docs/os-v4/HANDOFF-ADMIN.md, OS·69): la pestaña «4 · Clases» del Estudio, mudada al panel del OS
// sobre el MISMO back (`/api/admin/clases`, server/clases_admin_api.py), sin cambiarlo. Aquí no hay React: los tipos del
// contrato, las llamadas, la subida a S3 y lo que se enseña. La pantalla está en screens/admin/.
//
// · Todo lo que llega del servidor (títulos, nombres de archivo, ligas) es del dueño o de sus datos: aquí no se arma HTML con
//   nada de eso; React lo pinta siempre como texto.
// · Los LÍMITES (extensiones, tamaño, largo del título…) los dice el servidor en cada lista: el OS no los inventa.
// · La clave del video en S3 la elige el servidor (clases/<id>/video.<ext>) y aquí nunca se ve.
// · Nada de esto llama a un proveedor de pago: subir, confirmar y medir no cuestan.
import { SIN_API } from './api';

export type OrigenClase = 'archivo' | 'liga';

export interface Clase {
  id: string;
  numero: number;
  titulo: string;
  resumen: string | null;
  /** AAAA-MM-DD. */
  grabada_en: string | null;
  origen: OrigenClase;
  /** El nombre del archivo tal como lo vio la persona (solo para mostrar). */
  nombre_original: string | null;
  liga: string | null;
  bytes: number | null;
  duracion_s: number | null;
  /** borrador · subiendo · subido (S1). Los que escriba el worker después se pintan tal cual. */
  estado: string;
  paso: string | null;
  error: string | null;
  publicada: boolean;
  indice?: unknown;
  creado: string;
  actualizado: string;
  archivada_en?: string | null;
  // Grabaciones (contrato v1, docs/AULA-GRABACIONES.md): `null` en las clases de S1, que no tienen curso. Los tipos de lo de
  // adentro están en lib/admin/grabaciones.ts; aquí solo se dice que llegan.
  leccion_id?: string | null;
  curso?: string | null;
  familia?: string | null;
  /** El lugar dentro del curso (es el mismo `numero`). */
  orden?: number | null;
  /** Al retirarla (G3b): `retirada`, y `mover_pendiente` si Loom no dejó moverla a «Retiradas» (ya quedó privada). */
  loom?: { url: string | null; visibilidad?: string | null; retirada?: boolean | null; mover_pendiente?: boolean | null } | null;
  version?: number | null;
  /** El id de la clase que esta sustituye. */
  sustituye?: string | null;
  /** `liga` puede venir en null aunque el post sí salió (G3c). `borrado_en`: se borró de Skool al retirar o sustituir. */
  post?: { estado: string; texto: string | null; liga: string | null; publicado_en?: string | null; borrado_en?: string | null } | null;
  operacion?: OperacionClase | null;
  /** G4: la carpeta del Aula de Skool elegida al subir (`null`: la fija del curso, o la raíz). */
  seccion?: string | null;
  /** G4: la página de la lección en el Aula de Skool, si el OS la creó. `url` es su liga dentro del Aula. */
  aula?: AulaClase | null;
}

export interface AulaClase {
  pagina?: string | null;
  curso_id?: string | null;
  seccion?: string | null;
  url?: string | null;
  /** `borrador` | `publicada` | `despublicada` */
  estado?: string | null;
  publicada_en?: string | null;
  despublicada_en?: string | null;
}

/** Una carpeta del Aula de Skool que se puede elegir al subir (G4). */
export interface SeccionAula {
  id: string;
  titulo: string;
}

/** La última operación de una lección: la escribe el API y la avanza el worker. */
export interface OperacionClase {
  tipo: string;
  estado: string;
  /** `inicio` al empezar el paso; `fin` al quedar hecho, en error u omitido (G3). */
  pasos: { paso: string; estado: string; error: string | null; intentos: number; inicio?: string | null; fin?: string | null }[];
  costo?: { estimado_usd: number; visto_usd?: number; sin_precio?: string[] } | null;
  creada_por?: string | null;
  creada?: string | null;
  actualizada?: string | null;
}

export interface LimitesClases {
  max_bytes: number;
  extensiones: string[];
  content_types: string[];
  presign_s: number;
  duracion_min_s: number;
  duracion_max_s: number;
  titulo_max: number;
  resumen_max: number;
  /** El servidor los manda; si algún día faltan, el OS no inventa un tope. */
  numero_min?: number;
  numero_max?: number;
  liga_max?: number;
  /** Grabaciones: el tope de una grabación que va a Loom (4 GB). */
  max_bytes_grabacion?: number;
}

/** Una familia del Aula y sus cursos, en orden (la misma forma que `familias` en catalogo.json). */
export interface Familia {
  nombre: string;
  primero?: boolean;
  cursos: string[];
}

export interface ListaClases {
  clases: Clase[];
  limites: LimitesClases;
  /** Grabaciones: la lista de familias del catálogo. Sin catálogo en la tabla llega vacía. */
  familias?: Familia[];
  /** G4: solo los cursos donde la carpeta del Aula se elige al subir (hoy, Vende 24/7), con sus opciones. */
  secciones_aula?: Record<string, SeccionAula[]>;
}

export interface Subida {
  url: string;
  content_type: string;
  expira_s: number;
  /** Identifica ESTA subida: confirmar y cancelar lo devuelven para que una subida vieja no toque la nueva. */
  token?: string;
}

// ---------------------------------------------------------------------------
// La llamada al API

/** Un error del API. `detalle` es el `{codigo, texto}` del servidor cuando lo trae. */
export class ErrorApi extends Error {
  readonly estado: number;
  readonly detalle: unknown;

  constructor(estado: number, mensaje: string, detalle: unknown) {
    super(mensaje);
    this.name = 'ErrorApi';
    this.estado = estado;
    this.detalle = detalle;
  }
}

export const SIN_CONEXION = 'No hay conexión. Revisa tu internet y vuelve a intentar.';

/**
 * El texto que se enseña para una respuesta que no salió bien. Puro, para probarlo sin red.
 * `esJson` falso: lo que contestó no es el API (Vite solo, o un servidor estático).
 */
export function textoDeFalla(estado: number, detalle: unknown, esJson: boolean): string {
  if (estado === 0) return SIN_CONEXION;
  if (!esJson) return SIN_API;
  if (typeof detalle === 'string' && detalle.trim()) return detalle;
  if (detalle && typeof detalle === 'object') {
    const t = (detalle as { texto?: unknown }).texto;
    if (typeof t === 'string' && t.trim()) return t;
  }
  if (estado === 401) return 'Tu sesión terminó. Vuelve a entrar con tu cuenta de administrador.';
  // el 422 de FastAPI trae una lista técnica: se dice lo que la persona puede hacer, sin el código
  if (estado === 422) return 'Revisa lo que escribiste: hay un dato que no es válido.';
  return `Algo salió mal (HTTP ${estado}). Inténtalo en unos minutos.`;
}

type Metodo = 'GET' | 'POST' | 'PATCH' | 'DELETE';

interface Pedido {
  metodo?: Metodo;
  cuerpo?: unknown;
  senal?: AbortSignal;
}

/** Pide al API del mismo dominio con la cookie `token` de siempre. Un error del servidor llega como `ErrorApi` con su texto. */
export async function pedirApi<T>(ruta: string, p: Pedido = {}): Promise<T> {
  if (!ruta.startsWith('/api/')) throw new Error('pedirApi(): solo rutas /api/… del propio sitio');
  const metodo = p.metodo ?? (p.cuerpo === undefined ? 'GET' : 'POST');
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = { method: metodo, credentials: 'same-origin', headers };
  if (p.senal) init.signal = p.senal;
  if (p.cuerpo !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(p.cuerpo);
  }
  let r: Response;
  try {
    r = await fetch(ruta, init);
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ErrorApi(0, SIN_CONEXION, null);
  }
  if (r.status === 204) return undefined as T;
  const esJson = (r.headers.get('content-type') ?? '').includes('application/json');
  let datos: unknown = undefined;
  if (esJson) {
    try {
      datos = await r.json();
    } catch {
      datos = undefined;
    }
  }
  if (!r.ok || !esJson) {
    const detalle = datos && typeof datos === 'object' && 'detail' in datos ? (datos as { detail: unknown }).detail : datos;
    // un 200 que no es JSON tampoco es el API (el index.html de un servidor estático)
    throw new ErrorApi(r.ok ? 404 : r.status, textoDeFalla(r.status, detalle, esJson), detalle);
  }
  return datos as T;
}

// ---------------------------------------------------------------------------
// Las rutas de /api/admin/clases

const BASE = '/api/admin/clases';
const ruta = (id: string, sufijo = '') => `${BASE}/${encodeURIComponent(id)}${sufijo}`;

export const cargarClases = (archivadas: boolean, senal?: AbortSignal) =>
  pedirApi<ListaClases>(`${BASE}?archivadas=${archivadas ? 1 : 0}`, senal ? { senal } : {});

export interface NuevaClase {
  clave: string;
  numero: number;
  titulo: string;
  origen: OrigenClase;
  resumen?: string;
  grabada_en?: string;
  liga?: string;
  /** Grabaciones: con curso, la clase es una lección del Aula y `numero` es su lugar en el curso. */
  curso?: string;
  /** G4: la carpeta del Aula (uno de `secciones_aula[curso]`, o `null` = la raíz). Solo en los cursos que la eligen. */
  seccion?: string | null;
}

/** Lo que se cambia de una clase. `null` borra el resumen o la fecha; la liga solo se cambia (no se borra) y solo en una clase que es una liga. */
export interface CambiosClase {
  numero?: number;
  titulo?: string;
  resumen?: string | null;
  grabada_en?: string | null;
  liga?: string;
}

export const crearClase = (c: NuevaClase) => pedirApi<{ clase: Clase }>(BASE, { cuerpo: c }).then((r) => r.clase);

export const editarClase = (id: string, cambios: CambiosClase) =>
  pedirApi<{ clase: Clase }>(ruta(id), { metodo: 'PATCH', cuerpo: cambios }).then((r) => r.clase);

/** El permiso de subida: el servidor elige la clave y firma el PUT. */
export const pedirSubida = (id: string, archivo: File) =>
  pedirApi<Subida>(ruta(id, '/subida'), {
    cuerpo: { archivo: archivo.name, content_type: archivo.type || 'video/mp4', bytes: archivo.size },
  });

/** `token`: el de la subida que se confirma. Sin él (una subida que quedó a medias) el servidor confirma como siempre. */
export const confirmarSubida = (id: string, nombre?: string, token?: string) =>
  pedirApi<{ clase: Clase }>(ruta(id, '/confirmar'), { cuerpo: { ...(nombre ? { nombre } : {}), ...(token ? { token } : {}) } }).then((r) => r.clase);

export const medirClase = (id: string) => pedirApi<{ clase: Clase }>(ruta(id, '/medir'), { metodo: 'POST' }).then((r) => r.clase);

export const cancelarSubida = (id: string, token?: string) =>
  pedirApi<{ clase: Clase }>(ruta(id, '/cancelar'), token ? { cuerpo: { token } } : { metodo: 'POST' }).then((r) => r.clase);

/** La vista previa: una URL firmada que caduca. No se guarda en ningún lado ni se muestra como texto. */
export const urlDeVideo = (id: string) => pedirApi<{ url: string; expira_s: number }>(ruta(id, '/video'));

/** Archivar es un borrado suave: el servidor marca la clase y no toca el video. */
export const archivarClase = (id: string) => pedirApi<{ ok: boolean }>(ruta(id), { metodo: 'DELETE' });

export const restaurarClase = (id: string) => pedirApi<{ clase: Clase }>(ruta(id, '/restaurar'), { metodo: 'POST' }).then((r) => r.clase);

// ---------------------------------------------------------------------------
// Por qué falló una llamada

/** El `codigo` del error del servidor (`{codigo, texto}`), si lo trae. */
export function codigoDe(e: unknown): string | undefined {
  if (!(e instanceof ErrorApi) || typeof e.detalle !== 'object' || e.detalle === null) return undefined;
  const codigo = (e.detalle as { codigo?: unknown }).codigo;
  return typeof codigo === 'string' ? codigo : undefined;
}

/** Confirmar dice que el video que llegó NO sirve: reintentar no lo arregla, hay que soltar la subida y subir otro. */
const RECHAZOS_DE_CONFIRMAR = new Set(['archivo_no_esta', 'video_vacio', 'tamano_invalido', 'tipo_no_soportado']);

export const esRechazoDefinitivo = (e: unknown) => RECHAZOS_DE_CONFIRMAR.has(codigoDe(e) ?? '');

/** 409: esta subida ya no es la vigente (se empezó otra o se canceló). El servidor no tocó nada. */
export const esSubidaCambio = (e: unknown) => codigoDe(e) === 'subida_cambio';

/** Una respuesta que no dice si el servidor llegó a cambiar algo: sin red o un 5xx. */
export const esFalloAmbiguo = (e: unknown) => e instanceof ErrorApi && (e.estado === 0 || e.estado >= 500);

/** Lo que contestó no es el API (sin red, o el OS corre solo con Vite): la lista enseña la muestra. */
export const esSinApi = (e: unknown) => e instanceof ErrorApi && (e.estado === 0 || e.estado === 404);

// ---------------------------------------------------------------------------
// La subida directa a S3

export interface Avance {
  pct: number;
  cargados: number;
  total: number;
}

/**
 * El PUT directo a S3 con XHR (fetch no da progreso de subida, y un video pesa cientos de MB). No es /api ni lleva la cookie:
 * la URL firmada ya trae el permiso.
 */
export function subirConProgreso(subida: Pick<Subida, 'url' | 'content_type'>, archivo: File, alAvanzar: (a: Avance) => void): { hecho: Promise<void>; cancelar: () => void } {
  const xhr = new XMLHttpRequest();
  const hecho = new Promise<void>((resolver, rechazar) => {
    xhr.open('PUT', subida.url);
    xhr.setRequestHeader('Content-Type', subida.content_type);
    xhr.upload.onprogress = (ev) => {
      if (!ev.lengthComputable) return;
      alAvanzar({ pct: Math.round((100 * ev.loaded) / ev.total), cargados: ev.loaded, total: ev.total });
    };
    xhr.onload = () => (xhr.status < 300 ? resolver() : rechazar(new Error(`La subida a la nube falló (${xhr.status}). Inténtalo otra vez.`)));
    xhr.onerror = () => rechazar(new Error('La subida falló. Revisa tu conexión e inténtalo otra vez.'));
    xhr.onabort = () => rechazar(new Error('Subida cancelada.'));
    xhr.send(archivo);
  });
  return { hecho, cancelar: () => xhr.abort() };
}

// ---------------------------------------------------------------------------
// Lo que se enseña

const ESTADOS: Record<string, string> = {
  borrador: 'Borrador',
  subiendo: 'Subiendo',
  subido: 'Subido',
  procesando: 'Procesando',
  lista: 'Lista',
  error: 'Falló',
};

export const estaArchivada = (c: Clase) => Boolean(c.archivada_en) || c.estado === 'archivada';

/** La palabra del chip. Un estado que esta pantalla todavía no conoce se pinta tal cual (como texto). */
export const etiquetaEstado = (c: Clase) => (estaArchivada(c) ? 'Archivada' : (ESTADOS[c.estado] ?? c.estado));

export type TonoEstado = 'neutro' | 'subiendo' | 'listo' | 'falla';

export const tonoEstado = (estado: string): TonoEstado =>
  estado === 'subiendo' || estado === 'procesando' ? 'subiendo' : estado === 'subido' || estado === 'lista' ? 'listo' : estado === 'error' ? 'falla' : 'neutro';

/** Una clase sube su video solo desde borrador; con el video ya subido (o en proceso) se puede ver. */
export const tieneVideo = (c: Clase) => c.origen === 'archivo' && c.estado !== 'borrador' && c.estado !== 'subiendo' && (c.bytes ?? 0) > 0;

/** «1 h 02 min» · «45 min» · «50 s». */
export function duracionLarga(segundos: number): string {
  const total = Math.max(0, Math.round(segundos));
  if (total < 60) return `${total} s`;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  return h === 0 ? `${m} min` : `${h} h ${String(m).padStart(2, '0')} min`;
}

/** «824.0 MB» · «1.4 GB» (decimales). */
export const tamano = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${(bytes / 1e6).toFixed(1)} MB`);

const FECHA = new Intl.DateTimeFormat('es-MX', { dateStyle: 'long', timeZone: 'UTC' });

/** «12 de marzo de 2026». La fecha viene sin hora: se lee en UTC para que no baje un día. */
export function fechaLarga(iso: string | null): string | null {
  const dia = iso?.slice(0, 10) ?? '';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dia)) return null;
  const d = new Date(dia + 'T00:00:00Z');
  return Number.isNaN(d.getTime()) ? null : FECHA.format(d);
}

/** La liga solo se vuelve enlace si es https: `javascript:`, `file:` o `http:` se quedan como texto. */
export function ligaSegura(liga: string | null): string | null {
  if (!liga) return null;
  try {
    const u = new URL(liga);
    return u.protocol === 'https:' ? u.href : null;
  } catch {
    return null;
  }
}

export const ordenar = (clases: Clase[]) => [...clases].sort((a, b) => a.numero - b.numero || a.creado.localeCompare(b.creado));

/** Lo que se sabe del video ya subido: «Listo: 1 h 02 min · 1.4 GB». */
export function lineaDelVideo(c: Clase): string {
  if (!tieneVideo(c)) return '';
  const partes = [c.duracion_s != null ? duracionLarga(c.duracion_s) : null, c.bytes ? tamano(c.bytes) : null].filter(Boolean);
  return c.duracion_s != null ? `Listo: ${partes.join(' · ')}` : `Subido: ${partes.join(' · ')}. Falta medir cuánto dura.`;
}

/** Los puntos de código que cuenta el servidor (un emoji es uno, no dos). */
export const largo = (s: string) => [...s].length;

// ---------------------------------------------------------------------------
// El formulario

export interface Campos {
  numero: string;
  titulo: string;
  grabada_en: string;
  resumen: string;
  liga: string;
}

export const CAMPOS_VACIOS: Campos = { numero: '', titulo: '', grabada_en: '', resumen: '', liga: '' };

export const camposDe = (c: Clase): Campos => ({
  numero: String(c.numero),
  titulo: c.titulo,
  grabada_en: c.grabada_en?.slice(0, 10) ?? '',
  resumen: c.resumen ?? '',
  liga: c.liga ?? '',
});

/** El número que sigue: uno más que el mayor de la lista (o el mínimo, si no hay ninguna). */
export function numeroSiguiente(clases: Clase[], l: LimitesClases): string {
  const min = l.numero_min ?? 1;
  const mayor = clases.reduce((m, c) => Math.max(m, c.numero), min - 1);
  const n = mayor + 1;
  return l.numero_max !== undefined && n > l.numero_max ? '' : String(n);
}

export type ErroresCampos = Partial<Record<keyof Campos, string>>;

/** Lo mínimo que se revisa antes de molestar al servidor; los límites de verdad son del servidor, que vuelve a revisar y manda. */
export function validar(c: Campos, l: LimitesClases, ligaObligatoria = false): ErroresCampos {
  const e: ErroresCampos = {};
  const n = c.numero.trim();
  const min = l.numero_min ?? 1;
  const max = l.numero_max;
  if (!/^\d+$/.test(n)) e.numero = 'Escribe el número de la clase: un número entero, como 5.';
  else if (Number(n) < min || (max !== undefined && Number(n) > max)) {
    e.numero = max !== undefined ? `El número de la clase va de ${min} a ${max}.` : `El número de la clase empieza en ${min}.`;
  }
  if (!c.titulo.trim()) e.titulo = 'Escribe el título de la clase.';
  if (ligaObligatoria && !c.liga.trim()) e.liga = 'Pega la liga de la clase.';
  return e;
}

/** El cuerpo de «Guardar clase» para una clase nueva. Con liga, la clase es una liga de referencia (sin video); sin ella, lleva archivo. */
export function cuerpoNuevo(c: Campos, clave: string): NuevaClase {
  const resumen = c.resumen.trim();
  const liga = c.liga.trim();
  return {
    clave,
    numero: Number(c.numero.trim()),
    titulo: c.titulo.trim(),
    origen: liga ? 'liga' : 'archivo',
    ...(resumen ? { resumen } : {}),
    ...(c.grabada_en ? { grabada_en: c.grabada_en } : {}),
    ...(liga ? { liga } : {}),
  };
}

/** Solo lo que la persona cambió; el resumen y la fecha que dejó vacíos viajan como `null`. Vacío = nada cambió. */
export function cuerpoCambios(antes: Clase, c: Campos): CambiosClase {
  const cambios: CambiosClase = {};
  const numero = Number(c.numero.trim());
  if (numero !== antes.numero) cambios.numero = numero;
  if (c.titulo.trim() !== antes.titulo) cambios.titulo = c.titulo.trim();
  const opcional = (nuevo: string, viejo: string | null): string | null | undefined => (nuevo === (viejo ?? '') ? undefined : nuevo === '' ? null : nuevo);
  const resumen = opcional(c.resumen.trim(), antes.resumen);
  if (resumen !== undefined) cambios.resumen = resumen;
  const fecha = opcional(c.grabada_en, antes.grabada_en?.slice(0, 10) ?? null);
  if (fecha !== undefined) cambios.grabada_en = fecha;
  // la liga solo se edita en una clase que ES una liga (el servidor no deja ligas en las de archivo) y no se puede dejar vacía
  if (antes.origen === 'liga' && c.liga.trim() !== (antes.liga ?? '')) cambios.liga = c.liga.trim();
  return cambios;
}

/** El campo del formulario al que pertenece cada error del servidor (los demás van en un aviso general). */
export const CAMPO_DEL_ERROR: Record<string, keyof Campos> = {
  numero_invalido: 'numero',
  numero_repetido: 'numero',
  titulo_invalido: 'titulo',
  resumen_largo: 'resumen',
  fecha_invalida: 'grabada_en',
  liga_invalida: 'liga',
};

/** La «clave» que hace idempotente el doble clic: un UUID del navegador. */
export function claveNueva(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c && typeof c.randomUUID === 'function') return c.randomUUID();
  const b = c && typeof c.getRandomValues === 'function' ? c.getRandomValues(new Uint8Array(16)) : Uint8Array.from({ length: 16 }, () => Math.floor(Math.random() * 256));
  b[6] = (b[6]! & 0x0f) | 0x40;
  b[8] = (b[8]! & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// ---------------------------------------------------------------------------
// El archivo, contra los límites que dijo el servidor

export const extensionDe = (nombre: string) => {
  const i = nombre.lastIndexOf('.');
  return i < 0 ? '' : nombre.slice(i).toLowerCase();
};

/** El valor de `accept` del selector de archivos, con lo que el servidor admite. */
export const aceptar = (l: LimitesClases) => [...(l.extensiones ?? []), ...(l.content_types ?? [])].join(',') || undefined;

/** Por qué este archivo no se puede subir, o null. Es una cortesía: el servidor vuelve a revisar y manda. */
export function motivoDeRechazo(archivo: Pick<File, 'name' | 'size'>, l: LimitesClases): string | null {
  const permitidas = l.extensiones ?? [];
  if (permitidas.length && !permitidas.includes(extensionDe(archivo.name))) {
    return `Ese archivo no es de un tipo que se pueda subir. Elige un video ${permitidas.join(', ')}.`;
  }
  if (archivo.size <= 0) return 'Ese archivo está vacío. Elige otro video.';
  if (l.max_bytes && archivo.size > l.max_bytes) return `Ese video pesa ${tamano(archivo.size)} y lo máximo es ${tamano(l.max_bytes)}.`;
  return null;
}
