// ¿Cómo se llama la llama? La votación del nombre (24 dic 2026, la pidió el dueño; se vota hasta el
// 15 ene 2027). Después del cierre el dueño elige el nombre: hasta entonces la llama NO tiene nombre en
// ningún otro lado del OS.
//
// El contrato lo sirve Fase 1 (su propio PR):
//   GET  /api/os/llama             → {abierta, visto, voto: {opcion, nombre} | null, insignia, cierra}
//   POST /api/os/llama/visto       → la misma forma (idempotente)
//   POST /api/os/llama/voto {opcion, nombre} → la misma forma
//   Errores {codigo, texto}: voto_invalido 422, ya_votaste 409 (con el estado actual), votacion_cerrada 409,
//   sin_cuenta 503, no_disponible 503.
//
// La ventana sale UNA sola vez por persona, vote o no: en Inicio, con el roadmap armado, solo si el GET
// dice abierta y no visto; al mostrarla se marca «visto». Si el GET falla, no sale.
// La muestra (sin API) vive solo en local, en este navegador: fuera de local, sin API no hay ventana.
import { useEffect, useState } from 'react';

import { interpretar as interpretarComun, sinMuestraFuera, type Resultado } from './pregunta';
import { esLocal, modo, refrescar } from './sesion';

export const RUTA = '/api/os/llama';
export const MAX_NOMBRE = 20;

export type Opcion = 'lama' | 'lami' | 'otro';

export interface Voto {
  opcion: Opcion;
  nombre: string;
}

export interface EstadoLlama {
  abierta: boolean;
  visto: boolean;
  voto: Voto | null;
  /** La insignia «Le puse nombre a la llama» (se gana al votar). */
  insignia: boolean;
  /** Último día para votar, «2027-01-15». */
  cierra: string;
}

export const OPCIONES: readonly { id: Opcion; t: string; d?: string }[] = [
  { id: 'lama', t: 'Lama' },
  { id: 'lami', t: 'Lami' },
  { id: 'otro', t: 'Otro nombre', d: 'Tú lo propones' },
];

export const INSIGNIA = 'Le puse nombre a la llama';

const esOpcion = (v: unknown): v is Opcion => v === 'lama' || v === 'lami' || v === 'otro';

/** El estado del servidor, o null si no trae la forma del contrato. */
export function aEstado(v: unknown): EstadoLlama | null {
  if (!v || typeof v !== 'object') return null;
  const o = v as Record<string, unknown>;
  if (typeof o.abierta !== 'boolean' || typeof o.visto !== 'boolean' || typeof o.insignia !== 'boolean') return null;
  let voto: Voto | null = null;
  if (o.voto && typeof o.voto === 'object') {
    const w = o.voto as Record<string, unknown>;
    if (!esOpcion(w.opcion)) return null;
    voto = { opcion: w.opcion, nombre: typeof w.nombre === 'string' ? w.nombre : '' };
  } else if (o.voto !== null && o.voto !== undefined) {
    return null;
  }
  return { abierta: o.abierta, visto: o.visto, voto, insignia: o.insignia, cierra: typeof o.cierra === 'string' ? o.cierra : '' };
}

/** Los espacios seguidos valen uno y las orillas no cuentan. */
export const limpio = (t: string): string => t.split(/\s+/).filter(Boolean).join(' ');

/** Caracteres como los cuenta Python: un emoji vale uno. */
export const largo = (t: string): number => Array.from(limpio(t)).length;

/** El nombre por el que se vota: «Lama», «Lami» o la propuesta, ya limpia. */
export function nombreDe(opcion: Opcion | null, propio: string): string {
  if (opcion === 'lama') return 'Lama';
  if (opcion === 'lami') return 'Lami';
  if (opcion === 'otro') return limpio(propio);
  return '';
}

/** Lo que falta para poder votar, o null si ya se puede. */
export function faltaParaVotar(opcion: Opcion | null, propio: string): string | null {
  if (!opcion) return 'Elige un nombre.';
  if (opcion !== 'otro') return null;
  const n = largo(propio);
  if (n === 0) return 'Escribe tu propuesta.';
  if (n > MAX_NOMBRE) return `Tu propuesta pasa de ${MAX_NOMBRE} caracteres: acórtala.`;
  return null;
}

/** El nombre que se enseña de un voto: el del servidor o, si no lo trae, el de la opción. */
export const nombreDelVoto = (v: Voto): string => limpio(v.nombre) || nombreDe(v.opcion, '');

/** ¿Sale la ventana? Una sola vez, con el roadmap armado, abierta y sin ver, y si no hay otra ventana. */
export function debeSalir(x: { estado: EstadoLlama | null; armado: boolean; yaSalio: boolean; otraVentana: boolean }): boolean {
  return !!x.estado && x.estado.abierta && !x.estado.visto && x.armado && !x.yaSalio && !x.otraVentana;
}

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

/** «2027-01-15» → «15 de enero». Vacío si no es una fecha. */
export function cierreTxt(cierra: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(cierra);
  if (!m) return '';
  const mes = MESES[Number(m[2]) - 1];
  const dia = Number(m[3]);
  return mes && dia >= 1 && dia <= 31 ? `${dia} de ${mes}` : '';
}

// ── El cliente ──

export type ResLlama =
  | { tipo: 'ok'; estado: EstadoLlama }
  /** No hay API detrás (solo en local): la muestra. */
  | { tipo: 'sin_api' }
  /** `estado`: el que manda el servidor con un error (p. ej. ya_votaste). */
  | { tipo: 'error'; codigo: string; texto: string; estado?: EstadoLlama };

export const NO_RESPONDE = 'No pudimos conectar con Irremplazables OS. Inténtalo en unos minutos; si sigue igual, avísanos en Skool.';
export const VENCIDA = 'Tu sesión venció. Entra otra vez para votar.';
export const INCOMPLETO = 'La votación respondió algo que no entendimos. Inténtalo en unos minutos.';

/** Los errores del API llegan como `{detail: {codigo, texto}}` o como `{codigo, texto}` sueltos. */
const envuelto = (c: unknown): unknown =>
  c && typeof c === 'object' && !('detail' in c) && 'codigo' in c ? { detail: c } : c;

/** Qué hacer con una respuesta. Puro, para probarlo sin red. */
export function interpretar(estado: number, cuerpo: unknown, esJson: boolean, local: boolean): ResLlama | 'sin_sesion' {
  const r: Resultado<unknown> = sinMuestraFuera(interpretarComun<unknown>(estado, envuelto(cuerpo), esJson), local);
  if (r.tipo === 'sin_sesion') return 'sin_sesion';
  if (r.tipo === 'sin_api') return { tipo: 'sin_api' };
  if (r.tipo === 'error') {
    const actual = aEstado(r.extra?.actual ?? r.extra?.estado ?? r.extra);
    return { tipo: 'error', codigo: r.codigo, texto: r.texto, ...(actual ? { estado: actual } : {}) };
  }
  const e = aEstado(r.datos);
  return e ? { tipo: 'ok', estado: e } : { tipo: 'error', codigo: 'respuesta_rara', texto: INCOMPLETO };
}

async function una(ruta: string, init: RequestInit): Promise<ResLlama | 'sin_sesion'> {
  let r: Response;
  try {
    r = await fetch(ruta, { credentials: 'same-origin', ...init, headers: { Accept: 'application/json', ...(init.headers ?? {}) } });
  } catch {
    // sin red (o se cortó): es un error aun en local. La muestra solo sale cuando contesta algo que no
    // es el API (Vite solo), no a media votación con el API de verdad.
    if (navigator.onLine === false) return { tipo: 'error', codigo: 'sin_conexion', texto: 'No hay conexión. Revisa tu internet e inténtalo de nuevo.' };
    return { tipo: 'error', codigo: 'sin_red', texto: NO_RESPONDE };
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
  return interpretar(r.status, cuerpo, esJson, esLocal());
}

/** Un 401 renueva el token una vez y vuelve a pedir. */
async function pedir(ruta: string, init: RequestInit = {}): Promise<ResLlama> {
  const r = await una(ruta, init);
  if (r !== 'sin_sesion') return r;
  const otra = (await refrescar()) ? await una(ruta, init) : 'sin_sesion';
  return otra === 'sin_sesion' ? { tipo: 'error', codigo: 'sin_sesion', texto: VENCIDA } : otra;
}

const post = (cuerpo?: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  ...(cuerpo === undefined ? {} : { body: JSON.stringify(cuerpo) }),
});

// ── La muestra (solo en local, sin API): se guarda en este navegador ──

export const LLAVE_MUESTRA = 'irremplazables-os-llama';
const MUESTRA: EstadoLlama = { abierta: true, visto: false, voto: null, insignia: false, cierra: '2027-01-15' };

function leeMuestra(): EstadoLlama {
  try {
    return aEstado(JSON.parse(window.localStorage.getItem(LLAVE_MUESTRA) ?? 'null')) ?? MUESTRA;
  } catch {
    return MUESTRA;
  }
}

function guardaMuestra(e: EstadoLlama): EstadoLlama {
  try {
    window.localStorage.setItem(LLAVE_MUESTRA, JSON.stringify(e));
  } catch {
    /* sin localStorage la muestra no se recuerda */
  }
  return e;
}

/** Lo que haría el servidor con la muestra (mismas reglas del contrato). */
export function votoMuestra(e: EstadoLlama, v: Voto): ResLlama {
  if (!e.abierta) return { tipo: 'error', codigo: 'votacion_cerrada', texto: 'La votación ya cerró.', estado: e };
  if (e.voto) return { tipo: 'error', codigo: 'ya_votaste', texto: 'Ya votaste.', estado: e };
  if (faltaParaVotar(v.opcion, v.nombre)) return { tipo: 'error', codigo: 'voto_invalido', texto: 'Ese nombre no se puede usar: escribe de 1 a 20 caracteres.' };
  return { tipo: 'ok', estado: { ...e, visto: true, voto: { opcion: v.opcion, nombre: nombreDe(v.opcion, v.nombre) }, insignia: true } };
}

async function conMuestra(real: () => Promise<ResLlama>, deMuestra: () => ResLlama): Promise<ResLlama> {
  const m = await modo();
  if (m === 'caido') return { tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE };
  const r = m === 'muestra' ? { tipo: 'sin_api' as const } : await real();
  if (r.tipo !== 'sin_api') return r;
  const x = deMuestra();
  if (x.tipo === 'ok') guardaMuestra(x.estado);
  return x;
}

export const leerLlama = (): Promise<ResLlama> => conMuestra(() => pedir(RUTA), () => ({ tipo: 'ok', estado: leeMuestra() }));

export const marcarVisto = (): Promise<ResLlama> =>
  conMuestra(() => pedir(`${RUTA}/visto`, post()), () => ({ tipo: 'ok', estado: { ...leeMuestra(), visto: true } }));

/** Para «Lama» y «Lami» el nombre va con su opción; para «otro», la propuesta ya limpia. */
export const votar = (opcion: Opcion, propio: string): Promise<ResLlama> => {
  const v: Voto = { opcion, nombre: nombreDe(opcion, propio) };
  return conMuestra(() => pedir(`${RUTA}/voto`, post(v)), () => votoMuestra(leeMuestra(), v));
};

// ── El estado compartido (Inicio y Mi perfil leen el mismo) ──

export type VistaLlama = { tipo: 'cargando' } | { tipo: 'listo'; estado: EstadoLlama } | { tipo: 'error'; codigo: string; texto: string };

let actual: VistaLlama = { tipo: 'cargando' };
let enVuelo: Promise<void> | null = null;
let pedido = false;
/** La ventana ya salió en esta carga de página (aunque «visto» no se haya podido guardar). */
let salio = false;
const oyentes = new Set<(v: VistaLlama) => void>();

function pon(v: VistaLlama): void {
  actual = v;
  oyentes.forEach((f) => f(v));
}

/** Guarda lo que respondió el servidor (después de votar o de marcar visto). */
export function guarda(e: EstadoLlama): void {
  pon({ tipo: 'listo', estado: e });
}

function cargar(): Promise<void> {
  pedido = true;
  enVuelo ??= leerLlama().then((r) => {
    enVuelo = null;
    pon(r.tipo === 'ok' ? { tipo: 'listo', estado: r.estado } : r.tipo === 'error' ? r : { tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE });
  });
  return enVuelo;
}

/** El estado de la votación. Se pide una vez por carga de página. */
export function useLlama(): VistaLlama {
  const [v, setV] = useState<VistaLlama>(actual);
  useEffect(() => {
    oyentes.add(setV);
    setV(actual);
    // si la vez anterior falló, se vuelve a pedir al volver a la pantalla
    if (!pedido || actual.tipo === 'error') void cargar();
    return () => {
      oyentes.delete(setV);
    };
  }, []);
  return v;
}

export const yaSalio = (): boolean => salio;
export const marcaQueSalio = (): void => {
  salio = true;
};

/** Solo para las pruebas: olvida lo que ya se trajo. */
export function olvidar(): void {
  actual = { tipo: 'cargando' };
  enVuelo = null;
  pedido = false;
  salio = false;
  oyentes.clear();
}
