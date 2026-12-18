// Lo que devuelve el panel de administrador (server/panel_admin_api.py, que lee
// pipeline/dynamo/panel.py). Las fechas son texto UTC con 6 decimales
// («2026-12-07 18:00:00.000000»): ordenar el texto es ordenar el tiempo.

export type Vista = 'costos' | 'miembros' | 'invitador';

export interface Gasto {
  usd: number;
  llamadas: number;
  /** Llamadas sin tarifa en tools/pricing.json: sus dólares NO están en `usd`. */
  sin_precio: number;
  miembros: number;
}

export interface GastoMiembro {
  herramienta: string;
  /** El sub de Cognito, o «-» si la llamada no traía usuario. */
  usuario: string;
  usd: number;
  llamadas: number;
  sin_precio: number;
  correo: string | null;
  nombre: string | null;
  sin_usuario: boolean;
  /** La última llamada (texto UTC). null si la fila es de antes del desglose por día. */
  ultima: string | null;
}

/** Un día del mes (UTC), en ceros si no hubo llamadas. */
export interface Dia {
  /** «2026-12-07» */
  dia: string;
  usd: number;
  llamadas: number;
  sin_precio: number;
  /** Miembros distintos que usaron IA ese día. */
  miembros: number;
}

/** Lo de un miembro sumando todas sus herramientas. */
export interface Persona {
  usuario: string;
  correo: string | null;
  nombre: string | null;
  sin_usuario: boolean;
  usd: number;
  llamadas: number;
  sin_precio: number;
  ultima: string | null;
}

export interface Costos {
  /** «2026-12», el mes en UTC (como factura el proveedor). */
  mes: string;
  /** La herramienta filtrada («coi»), o null = todas. Con filtro, TODO es solo de ella. */
  herramienta: string | null;
  /** Las herramientas del selector: las que hoy anotan más las que tuvieron llamadas ese mes. */
  opciones: string[];
  total: Gasto;
  herramientas: Record<string, Gasto>;
  /** Del que más gasta al que menos, por herramienta. */
  por_miembro: GastoMiembro[];
  /** Todos los días del mes, del 1 al último. */
  dias: Dia[];
  /** Lo del total que no tiene día (anotado antes del desglose): total = días + sin_dia. */
  sin_dia: { usd: number; llamadas: number; sin_precio: number };
  /** Del uso más reciente al más viejo (los sin `ultima` al final, por gasto). */
  por_persona: Persona[];
}

export interface Envio {
  id: number;
  correo: string;
  /** 0 = invitación, 1..3 = R1..R3. */
  paso: number;
  nombre_paso: string;
  origen: 'bot' | 'manual' | 'historial' | 'pagina';
  /** enviado · enviando · ensayo · fallo:<código> */
  resultado: string;
  detalle: string | null;
  creado: string;
}

export type EstadoExport = 'ok' | 'revisar' | 'excluido';

export interface Miembro {
  correo: string;
  nombre: string | null;
  plan: string | null;
  categoria: string | null;
  precio: string | null;
  ingreso: string | null;
  /** null: la fila nunca vino en un export (p. ej. una cuenta de prueba). */
  estado: EstadoExport | null;
  /** Está en el export vigente (la última carga completa del CSV). */
  en_export: boolean;
  /** Ya tiene cuenta en el OS (su fila trae `sub`). */
  tiene_cuenta: boolean;
  creado: string | null;
  /** Correos que de verdad salieron (enviado o enviando). */
  enviados: number;
  /** El último envío, de cualquier resultado. */
  ultima: Envio | null;
  /** Lo que avisó StickyHive de Skool: el instante (texto UTC) de cada cosa, o null. */
  skool: AvisosSkool;
  /** Cuándo la suspendió un admin desde el panel (null: no está suspendida). */
  suspendido_en: string | null;
  /** Va en «Bajas por revisar»: tiene cuenta, no está suspendida y salió de Skool sin regresar. */
  baja: boolean;
}

export interface AvisosSkool {
  /** Entró a la comunidad (el alta llegó por StickyHive). */
  entro: string | null;
  /** Su acceso a Skool terminó. */
  se_fue: string | null;
  /** Pidió cancelar; conserva el acceso hasta `acceso_termina`. */
  cancela: string | null;
  acceso_termina: string | null;
  /** Volvió a pagar o cambió de plan. */
  regreso: string | null;
  /** Le rechazaron la tarjeta. */
  tarjeta: string | null;
}

export interface Miembros {
  vigente_desde: string | null;
  resumen: {
    total: number;
    en_export: number;
    con_cuenta: number;
    sin_cuenta: number;
    revisar: number;
    excluidos: number;
    nunca_invitados: number;
    /** Las de «Bajas por revisar», estén o no en el export vigente. */
    bajas: number;
  };
  miembros: Miembro[];
}

export interface Interruptor {
  modo: 'apagado' | 'ensayo' | 'activo';
  tope: number;
  cada_dias: number;
  frecuencia: string;
  nota: string | null;
  creado: string | null;
  nunca_puesto?: boolean;
}

export interface Invitador {
  ahora: string;
  interruptor: Interruptor;
  historial: Interruptor[];
  avisos: string[];
  reloj: { siguiente_salida: string; toca: boolean; ultima_corrida: string | null; proxima_corrida: string };
  cupo: { corte: string; tope: number; envios_hoy: number; libre: number; libre_bot: number; reserva_pagina: number };
  /** origen → resultado → cuántos, desde el corte de hoy (09:00 UTC). */
  hoy: Record<string, Record<string, number>>;
  cargas: { visto_en: string; filas: number | null; creado: string | null }[];
  revisar: { correo: string; nombre: string | null; plan: string | null; ingreso: string | null }[];
  altas: { correo: string; nombre: string | null; plan: string | null; estado: EstadoExport | null; creado: string; tiene_cuenta: boolean }[];
  /** El más nuevo primero. */
  recientes: Envio[];
  atorados: Envio[];
  bot: { disponible: boolean; motivo: string };
}

export interface Datos {
  costos: Costos;
  miembros: Miembros;
  invitador: Invitador;
}
