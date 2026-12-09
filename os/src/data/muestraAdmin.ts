// Datos de MUESTRA del panel de administrador: la misma forma que devuelve
// /api/admin/panel/* (lib/admin/tipos.ts). Se enseñan solo cuando no hay API
// detrás (D-H6) y siempre con su aviso. Correos @ejemplo.com: nadie real.
import { diaCentro } from '../lib/admin/formato';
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
    return {
      correo, nombre, plan, categoria: plan, precio: plan === 'fai' ? '$0' : plan === 'anual' ? '$197' : '$29',
      ingreso: dias === null ? null : ingresoHace(ahora, dias),
      estado, en_export: enExport, tiene_cuenta: cuenta,
      creado: dias === null ? null : antes(ahora, Math.max(0, dias - 1) * 24 + 2),
      enviados, ultima: ult ? envio(100 + i, correo, ult[0], ult[1], ult[2], antes(ahora, ult[3])) : null,
    };
  }).sort((a, b) => a.correo.localeCompare(b.correo));
}

function miembros(ahora: Date = new Date()): Miembros {
  const todos = lista(ahora);
  const del = todos.filter((m) => m.en_export);
  return {
    vigente_desde: antes(ahora, 2 * 24),
    resumen: {
      total: todos.length,
      en_export: del.length,
      con_cuenta: todos.filter((m) => m.tiene_cuenta).length,
      sin_cuenta: del.filter((m) => !m.tiene_cuenta).length,
      revisar: del.filter((m) => m.estado === 'revisar').length,
      excluidos: del.filter((m) => m.estado === 'excluido').length,
      nunca_invitados: del.filter((m) => !m.tiene_cuenta && m.enviados === 0 && m.estado !== 'excluido').length,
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
