// Datos de MUESTRA del panel de administrador: la misma forma que devuelve
// /api/admin/panel/* (lib/admin/tipos.ts). Se enseñan solo cuando no hay API
// detrás (D-H6) y siempre con su aviso. Correos @ejemplo.com: nadie real.
import { diaCentro } from '../lib/admin/formato';
import type { Clase, Familia, ListaClases, OperacionClase } from '../lib/admin/clases';
import type { Costos, Dia, Envio, GastoMiembro, Invitador, Miembro, Miembros, Persona } from '../lib/admin/tipos';

const DOM = '@ejemplo.com';

const GENTE: readonly (readonly [string, string, string])[] = [
  ['camila', 'Camila Duarte', 'anual'],
  ['tomas', 'Tomás Aguirre', 'mensual'],
  ['marisol', 'Marisol Vega', 'anual'],
  ['julian', 'Julián Rocha', 'mensual'],
  ['renata', 'Renata Salgado', 'fai'],
  ['andres', 'Andrés Molina', 'anual'],
  ['lucia', 'Lucía Fernández', 'mensual'],
  ['diego', 'Diego Ibarra', 'anual'],
  ['valeria', 'Valeria Quintero', 'mensual'],
  ['sofia', 'Sofía Cárdenas', 'anual'],
];

function envio(id: number, correo: string, paso: number, origen: Envio['origen'], resultado: string, creado: string): Envio {
  return {
    id, correo, paso, nombre_paso: ['invitación', 'R1', 'R2', 'R3'][paso] ?? String(paso), origen, resultado,
    detalle: origen === 'historial' ? 'tanda1.txt' : null, creado,
  };
}

/** Texto UTC del servidor («2026-12-07 18:00:00.000000») de `horas` antes de `ahora`. */
function antes(ahora: Date, horas: number): string {
  return new Date(ahora.getTime() - horas * 3_600_000).toISOString().replace('T', ' ').replace(/\.(\d{3})Z$/, '.$1000');
}

/** El ingreso como lo guarda la carga del CSV: el día (en hora centro) de hace `dias`, a medianoche. */
function ingresoHace(ahora: Date, dias: number): string {
  return `${diaCentro(new Date(ahora.getTime() - dias * 86_400_000))} 00:00:00.000000`;
}

/** Lo que avisó StickyHive en la muestra, en horas atrás (acceso_termina: horas ADELANTE). */
const SKOOL: Readonly<Record<string, { entro?: number; se_fue?: number; cancela?: number; acceso_termina?: number; regreso?: number; tarjeta?: number; suspendido?: number }>> = {
  lucia: { entro: 1 },                                 // el alta llegó por StickyHive, el CSV aún no la trae
  camila: { se_fue: 2 * 24 },                          // se fue y sigue entrando: baja por revisar
  marisol: { se_fue: 6 * 24, suspendido: 24 },         // ya la suspendieron: se puede reactivar
  tomas: { tarjeta: 20 },
  valeria: { cancela: 3 * 24, acceso_termina: 20 * 24 },
};

function avisos(ahora: Date, u: string): Pick<Miembro, 'skool' | 'suspendido_en'> {
  const k = SKOOL[u] ?? {};
  const h = (n: number | undefined) => (n === undefined ? null : antes(ahora, n));
  return {
    skool: {
      entro: h(k.entro), se_fue: h(k.se_fue), cancela: h(k.cancela), regreso: h(k.regreso), tarjeta: h(k.tarjeta),
      acceso_termina: k.acceso_termina === undefined ? null : antes(ahora, -k.acceso_termina),
    },
    suspendido_en: h(k.suspendido),
  };
}

/** La misma regla que el servidor (pipeline/dynamo/skool_eventos.py `es_baja`), con el export vigente de la muestra. */
function esBaja(m: Omit<Miembro, 'baja'>, vigente: string): boolean {
  if (!m.tiene_cuenta || m.suspendido_en) return false;
  const salidas = [m.skool.se_fue, m.estado !== null && !m.en_export ? vigente : null].filter((x): x is string => !!x);
  if (salidas.length === 0) return false;
  const salida = salidas.sort().at(-1)!;
  const regreso = [m.skool.regreso, m.skool.entro].filter((x): x is string => !!x).sort().at(-1);
  return !(regreso && regreso > salida);
}

function lista(ahora: Date): Miembro[] {
  // [tiene cuenta, estado, en el export, envíos que salieron, días desde el ingreso
  //  (null: nunca vino en un export), [paso, origen, resultado, horas atrás] del último envío]
  const casos: readonly [boolean, Miembro['estado'], boolean, number, number | null, [number, Envio['origen'], string, number] | null][] = [
    [true, 'ok', true, 1, 40, [0, 'historial', 'enviado', 16 * 24]],
    [false, 'ok', true, 2, 9, [1, 'bot', 'enviado', 3]],
    [true, 'ok', true, 1, 35, [0, 'historial', 'enviado', 16 * 24]],
    [false, 'revisar', true, 0, 2, null],
    [false, 'ok', true, 0, 5, [0, 'bot', 'fallo:InvalidParameterException', 3]],
    [false, 'ok', true, 1, 1, [0, 'pagina', 'enviado', 5]],
    [false, 'ok', true, 0, 0, null],
    [false, 'excluido', true, 0, 26, null],
    [false, 'ok', false, 3, 80, [2, 'bot', 'enviado', 9 * 24]],
    [true, null, false, 0, null, null],
  ];
  return GENTE.map(([u, nombre, plan], i) => {
    const [cuenta, estado, enExport, enviados, dias, ult] = casos[i]!;
    const correo = u + DOM;
    const m: Omit<Miembro, 'baja'> = {
      correo, nombre, plan, categoria: plan, precio: plan === 'fai' ? '$0' : plan === 'anual' ? '$197' : '$29',
      ingreso: dias === null ? null : ingresoHace(ahora, dias),
      estado, en_export: enExport, tiene_cuenta: cuenta,
      creado: dias === null ? null : antes(ahora, Math.max(0, dias - 1) * 24 + 2),
      enviados, ultima: ult ? envio(100 + i, correo, ult[0], ult[1], ult[2], antes(ahora, ult[3])) : null,
      ...avisos(ahora, u),
    };
    return { ...m, baja: esBaja(m, vigenteDesde(ahora)) };
  }).sort((a, b) => a.correo.localeCompare(b.correo));
}

/** La última carga completa del CSV en la muestra: hace dos días. */
function vigenteDesde(ahora: Date): string {
  return antes(ahora, 2 * 24);
}

function miembros(ahora: Date = new Date()): Miembros {
  const todos = lista(ahora);
  const del = todos.filter((m) => m.en_export);
  return {
    vigente_desde: vigenteDesde(ahora),
    resumen: {
      total: todos.length,
      en_export: del.length,
      con_cuenta: todos.filter((m) => m.tiene_cuenta).length,
      sin_cuenta: del.filter((m) => !m.tiene_cuenta).length,
      revisar: del.filter((m) => m.estado === 'revisar').length,
      excluidos: del.filter((m) => m.estado === 'excluido').length,
      nunca_invitados: del.filter((m) => !m.tiene_cuenta && m.enviados === 0 && m.estado !== 'excluido').length,
      bajas: todos.filter((m) => m.baja).length,
    },
    miembros: todos,
  };
}

// Costos: una lista de llamadas inventadas (pocas al día, COI) de la que sale TODO
// lo demás (el total, cada día, cada miembro), así que siempre cuadran entre sí.
const QUIENES: readonly (readonly [string, string | null, number])[] = [
  // [usuario, nombre (null: sin usuario), qué tan seguido usa IA de 0 a 1]
  ['sub-camila', 'Camila Duarte', 0.7],
  ['sub-marisol', 'Marisol Vega', 0.45],
  ['sub-sofia', 'Sofía Cárdenas', 0.3],
  ['sub-andres', 'Andrés Molina', 0.25],
  ['sub-lucia', 'Lucía Fernández', 0.15],
  ['-', null, 0.05],
];

/** Pseudoaleatorio con semilla (mulberry32): la misma muestra cada vez que se abre un mes. */
function azar(semilla: string): () => number {
  let h = 2166136261;
  for (const c of semilla) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = (h + 0x6d2b79f5) | 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const r6 = (x: number) => Math.round(x * 1e6) / 1e6;

/** Las del selector, como el servidor (`costos.CONOCIDAS`). Solo COI gasta: la Biblioteca no llama a un modelo. */
const OPCIONES = ['coi', 'biblioteca', 'pregunta'];

function costos(mes: string, ahora: Date = new Date(), herramienta = ''): Costos {
  const [anio, num] = mes.split('-').map(Number) as [number, number];
  const enMes = new Date(Date.UTC(anio, num, 0)).getUTCDate();
  const actual = ahora.getUTCFullYear() * 12 + ahora.getUTCMonth();
  const este = anio * 12 + (num - 1);
  // filtrar por otra herramienta que no sea COI da el mes en ceros, como el servidor
  const suya = !herramienta || herramienta === 'coi';
  const hasta = !suya ? 0 : este < actual ? enMes : este === actual ? ahora.getUTCDate() : 0;
  const rnd = azar(mes);
  const filas = new Map<string, GastoMiembro>();
  const dias: Dia[] = Array.from({ length: enMes }, (_, i) => ({
    dia: `${mes}-${String(i + 1).padStart(2, '0')}`, usd: 0, llamadas: 0, sin_precio: 0, miembros: 0,
  }));
  for (let n = 1; n <= hasta; n++) {
    const dia = dias[n - 1]!;
    for (const [usuario, nombre, ganas] of QUIENES) {
      if (rnd() > ganas) continue;
      const veces = 1 + Math.floor(rnd() * 4);
      const f = filas.get(usuario) ?? {
        herramienta: 'coi', usuario, usd: 0, llamadas: 0, sin_precio: 0, ultima: null, sin_usuario: usuario === '-',
        nombre, correo: nombre ? `${usuario.slice(4)}${DOM}` : null,
      };
      for (let k = 0; k < veces; k++) {
        const sinTarifa = rnd() < 0.04;
        const usd = sinTarifa ? 0 : r6(0.0008 + rnd() * 0.0018);
        f.llamadas += 1;
        dia.llamadas += 1;
        if (sinTarifa) {
          f.sin_precio += 1;
          dia.sin_precio += 1;
        }
        f.usd = r6(f.usd + usd);
        dia.usd = r6(dia.usd + usd);
      }
      const hora = String(8 + Math.floor(rnd() * 14)).padStart(2, '0');
      f.ultima = `${dia.dia} ${hora}:${String(Math.floor(rnd() * 60)).padStart(2, '0')}:00.000000`;
      dia.miembros += 1;
      filas.set(usuario, f);
    }
  }
  const por_miembro = [...filas.values()].sort((a, b) => b.usd - a.usd || b.llamadas - a.llamadas);
  const gasto = {
    usd: r6(por_miembro.reduce((a, f) => a + f.usd, 0)),
    llamadas: por_miembro.reduce((a, f) => a + f.llamadas, 0),
    sin_precio: por_miembro.reduce((a, f) => a + f.sin_precio, 0),
    miembros: por_miembro.length,
  };
  const por_persona: Persona[] = por_miembro
    .map((f): Persona => ({
      usuario: f.usuario, correo: f.correo, nombre: f.nombre, sin_usuario: f.sin_usuario,
      usd: f.usd, llamadas: f.llamadas, sin_precio: f.sin_precio, ultima: f.ultima,
    }))
    .sort((a, b) => (b.ultima ?? '').localeCompare(a.ultima ?? ''));
  return {
    mes, herramienta: herramienta || null, opciones: [...OPCIONES],
    total: gasto, herramientas: gasto.llamadas ? { coi: { ...gasto } } : {}, por_miembro, dias,
    sin_dia: { usd: 0, llamadas: 0, sin_precio: 0 }, por_persona,
  };
}

function invitador(): Invitador {
  // el invitador de muestra está fijo en el 7 dic 2026, 18:00 UTC (su `ahora`)
  const recientes = lista(new Date('2026-12-07T18:00:00Z')).map((m) => m.ultima).filter((e): e is Envio => e !== null)
    .sort((a, b) => b.creado.localeCompare(a.creado));
  const interruptor = { modo: 'activo' as const, tope: 40, cada_dias: 3, frecuencia: 'cada 3 días', nota: 'arranca el bot', creado: '2026-12-01 17:40:00.000000', nunca_puesto: false };
  return {
    ahora: '2026-12-07 18:00:00.000000',
    interruptor,
    historial: [interruptor, { modo: 'ensayo', tope: 40, cada_dias: 1, frecuencia: 'a diario', nota: 'primer día', creado: '2026-11-28 15:02:00.000000' }],
    avisos: [],
    reloj: { siguiente_salida: '2026-12-08 16:00:00.000000', toca: false, ultima_corrida: '2026-12-07 16:00:02.000000', proxima_corrida: '2026-12-10 16:00:00.000000' },
    cupo: { corte: '2026-12-07 09:00:00.000000', tope: 40, envios_hoy: 2, libre: 38, libre_bot: 33, reserva_pagina: 5 },
    hoy: { bot: { enviado: 1, fallo: 1 }, pagina: { enviado: 1 }, manual: {}, historial: {} },
    cargas: [
      { visto_en: '2026-12-05 10:00:00.000000', filas: 9, creado: '2026-12-05 12:00:00.000000' },
      { visto_en: '2026-11-20 10:00:00.000000', filas: 8, creado: '2026-11-20 12:00:00.000000' },
    ],
    revisar: [{ correo: 'julian' + DOM, nombre: 'Julián Rocha', plan: 'mensual', ingreso: '2026-10-06 00:00:00.000000' }],
    altas: [
      { correo: 'diego' + DOM, nombre: 'Diego Ibarra', plan: 'anual', estado: 'ok', creado: '2026-12-05 12:00:00.000000', tiene_cuenta: false },
      { correo: 'lucia' + DOM, nombre: 'Lucía Fernández', plan: 'mensual', estado: 'ok', creado: '2026-12-05 12:00:00.000000', tiene_cuenta: false },
    ],
    recientes,
    atorados: [],
    bot: { disponible: false, motivo: 'Lo que haría el bot hoy necesita la lista de cuentas de Cognito, y el API no tiene ese permiso. Míralo con tools/invitaciones.py hoy.' },
  };
}

export const muestra = { costos, miembros, invitador };

// ─────────────────────────────────────────── Grabaciones · clases (R6)

/** Los límites de muestra, iguales a los de pipeline/clases.py hoy. Con API, los dice el servidor en cada lista. */
const LIMITES_CLASES: ListaClases['limites'] = {
  max_bytes: 5 * 1024 ** 3,
  extensiones: ['.mp4', '.mov', '.m4v'],
  content_types: ['video/mp4', 'video/quicktime', 'video/x-m4v'],
  presign_s: 900,
  duracion_min_s: 60,
  duracion_max_s: 7200,
  titulo_max: 120,
  resumen_max: 140,
  numero_min: 1,
  numero_max: 999,
  liga_max: 500,
  max_bytes_grabacion: 4 * 1000 ** 3,
};

function clase(id: string, numero: number, titulo: string, extra: Partial<Clase>): Clase {
  return {
    id, numero, titulo, resumen: null, grabada_en: null, origen: 'archivo', nombre_original: null, liga: null, bytes: null,
    duracion_s: null, estado: 'borrador', paso: null, error: null, publicada: false, creado: '2026-12-01 18:00:00.000000',
    actualizado: '2026-12-01 18:00:00.000000', archivada_en: null, ...extra,
  };
}

// Grabaciones (OS·69.1): las familias y algunas lecciones de muestra en cada estado del contrato v1. Los nombres de familias y
// cursos son los del catálogo del Aula; los títulos, textos y ligas son inventados (ninguna liga de Loom es real).
const FAMILIAS: Familia[] = [
  { nombre: 'Academia de Fundamentos', primero: true, cursos: ['Prompting', 'Flash Básico'] },
  { nombre: 'Claude', cursos: ['Claude 101', 'Claude Chrome', 'Claude Cowork'] },
  { nombre: 'Marketing', cursos: ['Marketing v2.0', 'Marketing y Creación de Contenido con IA', 'Blotato'] },
  { nombre: 'Automatizaciones', cursos: ['Vende 24/7 en WhatsApp'] },
];

type Paso = OperacionClase['pasos'][number];
const PASOS_NUEVA = ['transcribir', 'trocear', 'resumir', 'subir_rag', 'subir_loom', 'publicar', 'redactar_post', 'publicar_post'];

/** Los pasos de una operación `nueva`: los primeros `hechos` hechos, el siguiente en `siguiente` y el resto pendientes. */
function pasos(hechos: number, siguiente: 'en_curso' | 'error' | 'pendiente' = 'pendiente', error: string | null = null): Paso[] {
  return PASOS_NUEVA.map((paso, i) => ({
    paso,
    estado: i < hechos ? 'hecho' : i === hechos ? siguiente : 'pendiente',
    error: i === hechos && siguiente === 'error' ? error : null,
    intentos: i < hechos || (i === hechos && siguiente !== 'pendiente') ? 1 : 0,
  }));
}

function operacion(tipo: string, estado: string, p: Paso[]): OperacionClase {
  return {
    tipo, estado, pasos: p, costo: { estimado_usd: 0.31, visto_usd: 0.31, sin_precio: ['pinecone', 'stickyhive'] },
    creada_por: 'muestra', creada: '2026-12-08T20:00:00Z', actualizada: '2026-12-08T20:06:00Z',
  };
}

const loom = (n: string) => ({ url: `https://www.loom.com/share/muestra-${n}`, visibilidad: 'PUBLIC' });

function leccion(id: string, curso: string, lugar: number, titulo: string, extra: Partial<Clase>): Clase {
  return clase(id, lugar, titulo, {
    curso, familia: FAMILIAS.find((f) => f.cursos.includes(curso))?.nombre ?? null, orden: lugar, leccion_id: null, loom: null,
    version: 1, sustituye: null, post: null, operacion: null, ...extra,
  });
}

const enLineaCon = (post: NonNullable<Clase['post']>, extra: Partial<Clase> = {}): Partial<Clase> => ({
  nombre_original: 'leccion.mp4', bytes: 640_000_000, duracion_s: 1490, estado: 'lista', publicada: true,
  resumen: 'Qué es, para qué sirve y un primer ejemplo de punta a punta.', post,
  operacion: operacion('nueva', post.estado === 'por_aprobar' ? 'esperando_aprobacion' : 'hecha', pasos(post.estado === 'por_aprobar' ? 7 : 8)),
  ...extra,
});

function lecciones(): Clase[] {
  return [
    leccion('cl-0000b001', 'Prompting', 1, 'Qué es un prompt', enLineaCon({ estado: 'publicado', texto: 'Nueva lección: qué es un prompt.', liga: null }, { leccion_id: 'prompting-01', loom: loom('prompting-01') })),
    leccion('cl-0000b011', 'Claude 101', 1, 'Qué es Claude y cómo se usa', enLineaCon({ estado: 'publicado', texto: 'Nueva lección en Claude 101.', liga: null }, { leccion_id: 'claude-101-01', loom: loom('claude-101-01') })),
    leccion('cl-0000b012', 'Claude 101', 2, 'Proyectos y conocimiento', enLineaCon({
      estado: 'por_aprobar',
      texto: '🎥 Nueva lección en Claude 101: «Proyectos y conocimiento».\n\nAprende a darle a Claude tus documentos una sola vez y a trabajar sobre ellos en cada conversación.\n\nYa está en el Aula.',
      liga: null,
    }, { leccion_id: 'claude-101-02', loom: loom('claude-101-02'), resumen: 'Cómo guardar tus documentos en un proyecto para no repetirlos en cada chat.' })),
    leccion('cl-0000b013', 'Claude 101', 3, 'Artefactos', {
      nombre_original: 'artefactos.mp4', bytes: 512_000_000, duracion_s: 1210, estado: 'procesando', paso: 'subir_loom', leccion_id: 'claude-101-03',
      operacion: operacion('nueva', 'en_curso', pasos(4, 'en_curso')),
    }),
    leccion('cl-0000b021', 'Claude Cowork', 1, 'Tu primer flujo en Cowork', { nombre_original: 'cowork-01.mp4', bytes: 1_380_000_000, duracion_s: 2765, estado: 'subido' }),
    leccion('cl-0000b022', 'Claude Cowork', 2, 'Conectores', {
      nombre_original: 'cowork-02.mp4', bytes: 900_000_000, duracion_s: 1980, estado: 'error', leccion_id: 'claude-cowork-02',
      error: 'Loom no contestó a tiempo. Reintenta en unos minutos.', paso: 'subir_loom',
      operacion: operacion('nueva', 'error', pasos(4, 'error', 'Loom no contestó a tiempo. Reintenta en unos minutos.')),
    }),
    leccion('cl-0000b031', 'Blotato', 1, 'Conecta tus redes', enLineaCon({ estado: 'omitido', texto: null, liga: null }, { leccion_id: 'blotato-01', loom: loom('blotato-01') })),
    leccion('cl-0000b032', 'Blotato', 1, 'Conecta tus redes (2026)', { sustituye: 'cl-0000b031', version: 2, leccion_id: 'blotato-01' }),
    leccion('cl-0000b041', 'Vende 24/7 en WhatsApp', 17, 'Respuestas automáticas', {}),
    // como llegan del import del catálogo (G2): de origen «liga», ya en línea, con la liga de Skool de relleno o ya puesta
    ...[1, 2].map((n) =>
      leccion(`cl-0000c00${n}`, 'Vende 24/7 en WhatsApp', n, n === 1 ? 'Introducción' : 'Tu catálogo en WhatsApp', {
        origen: 'liga', estado: 'lista', publicada: true, leccion_id: `vende-wpp-0${n}`, post: { estado: 'omitido', texto: null, liga: null },
        liga: n === 1 ? 'https://ejemplo.com/skool/POR-LLENAR-vende-wpp-01' : 'https://ejemplo.com/skool/vende-wpp-02',
        loom: n === 2 ? loom('vende-wpp-02') : null,
      }),
    ),
  ];
}

function retiradas(): Clase[] {
  return [
    leccion('cl-0000b051', 'Marketing v2.0', 3, 'Herramientas de 2024', {
      ...enLineaCon({ estado: 'publicado', texto: 'Nueva lección.', liga: null }, { leccion_id: 'marketing-v2-03', loom: loom('marketing-v2-03') }),
      publicada: false, archivada_en: '2026-12-02 16:00:00.000000',
      operacion: operacion('retirar', 'hecha', ['ocultar', 'borrar_rag', 'borrar_post', 'retirar_loom'].map((paso) => ({ paso, estado: 'hecho', error: null, intentos: 1 }))),
    }),
  ];
}

/** La lista de muestra de /api/admin/clases (`archivadas`: la de ?archivadas=1, que trae solo las archivadas). */
export function muestraClases(archivadas: boolean): ListaClases {
  const vivas = [
    clase('cl-0000a001', 1, 'Cómo darle contexto a Claude', {
      resumen: 'Qué contarle antes de pedirle algo.', grabada_en: '2026-11-18', nombre_original: 'clase-01.mp4',
      bytes: 824_000_000, duracion_s: 3725, estado: 'subido',
    }),
    clase('cl-0000a002', 2, 'Tu primer flujo en Cowork', {
      grabada_en: '2026-11-25', nombre_original: 'clase-02.mov', bytes: 1_380_000_000, estado: 'subido',
    }),
    clase('cl-0000a003', 3, 'Preguntas de la sesión en vivo', {}),
    clase('cl-0000a004', 4, 'Guía de atajos', { origen: 'liga', liga: 'https://ejemplo.com/guia-de-atajos', estado: 'borrador' }),
    ...lecciones(),
  ];
  const viejas = [
    clase('cl-0000a000', 1, 'Bienvenida (versión vieja)', {
      nombre_original: 'bienvenida.mp4', bytes: 210_000_000, duracion_s: 412, estado: 'subido', archivada_en: '2026-11-30 20:00:00.000000',
    }),
    ...retiradas(),
  ];
  return {
    clases: archivadas ? viejas : vivas,
    limites: LIMITES_CLASES,
    familias: FAMILIAS,
    // G4: el único curso que elige su carpeta del Aula al subir
    secciones_aula: {
      'Vende 24/7 en WhatsApp': [
        { id: 'sec-chicas', titulo: 'Empresas chicas' },
        { id: 'sec-grandes', titulo: 'Empresas grandes' },
        { id: 'sec-personal', titulo: 'Uso personal' },
      ],
    },
  };
}
