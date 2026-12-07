// Datos de MUESTRA del panel de administrador: la misma forma que devuelve
// /api/admin/panel/* (lib/admin/tipos.ts). Se enseñan solo cuando no hay API
// detrás (D-H6) y siempre con su aviso. Correos @ejemplo.com: nadie real.
import type { Costos, Envio, Invitador, Miembro, Miembros } from '../lib/admin/tipos';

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

function lista(): Miembro[] {
  // [tiene cuenta, estado, en el export, envíos que salieron, último envío]
  const casos: readonly [boolean, Miembro['estado'], boolean, number, Envio | null][] = [
    [true, 'ok', true, 1, envio(101, 'camila' + DOM, 0, 'historial', 'enviado', '2026-11-21 16:00:00.000000')],
    [false, 'ok', true, 2, envio(140, 'tomas' + DOM, 1, 'bot', 'enviado', '2026-12-07 16:00:02.000000')],
    [true, 'ok', true, 1, envio(102, 'marisol' + DOM, 0, 'historial', 'enviado', '2026-11-21 16:00:00.000000')],
    [false, 'revisar', true, 0, null],
    [false, 'ok', true, 0, envio(141, 'renata' + DOM, 0, 'bot', 'fallo:InvalidParameterException', '2026-12-07 16:00:03.000000')],
    [false, 'ok', true, 1, envio(142, 'andres' + DOM, 0, 'pagina', 'enviado', '2026-12-07 14:12:40.000000')],
    [false, 'ok', true, 0, null],
    [false, 'excluido', true, 0, null],
    [false, 'ok', false, 3, envio(90, 'valeria' + DOM, 2, 'bot', 'enviado', '2026-11-28 16:00:01.000000')],
    [true, null, false, 0, null],
  ];
  return GENTE.map(([u, nombre, plan], i) => {
    const [cuenta, estado, enExport, enviados, ultima] = casos[i]!;
    return {
      correo: u + DOM, nombre, plan, categoria: plan, precio: plan === 'fai' ? '$0' : plan === 'anual' ? '$197' : '$29',
      ingreso: estado ? `2026-${i < 6 ? '10' : '11'}-${String(3 + i).padStart(2, '0')} 00:00:00.000000` : null,
      estado, en_export: enExport, tiene_cuenta: cuenta,
      creado: estado ? (i >= 6 ? '2026-12-05 12:00:00.000000' : '2026-11-20 12:00:00.000000') : null,
      enviados, ultima,
    };
  }).sort((a, b) => a.correo.localeCompare(b.correo));
}

function miembros(): Miembros {
  const todos = lista();
  const del = todos.filter((m) => m.en_export);
  return {
    vigente_desde: '2026-12-05 10:00:00.000000',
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

function costos(mes: string): Costos {
  const filas = [
    { herramienta: 'coi', usuario: 'sub-camila', usd: 0.0412, llamadas: 31, sin_precio: 0, correo: 'camila' + DOM, nombre: 'Camila Duarte', sin_usuario: false },
    { herramienta: 'coi', usuario: 'sub-marisol', usd: 0.0187, llamadas: 14, sin_precio: 2, correo: 'marisol' + DOM, nombre: 'Marisol Vega', sin_usuario: false },
    { herramienta: 'coi', usuario: 'sub-sofia', usd: 0.0064, llamadas: 5, sin_precio: 0, correo: 'sofia' + DOM, nombre: 'Sofía Cárdenas', sin_usuario: false },
    { herramienta: 'coi', usuario: '-', usd: 0.0011, llamadas: 1, sin_precio: 0, correo: null, nombre: null, sin_usuario: true },
  ];
  const usd = Math.round(filas.reduce((a, f) => a + f.usd, 0) * 1e6) / 1e6;
  const llamadas = filas.reduce((a, f) => a + f.llamadas, 0);
  const sin = filas.reduce((a, f) => a + f.sin_precio, 0);
  const gasto = { usd, llamadas, sin_precio: sin, miembros: filas.length };
  return { mes, total: gasto, herramientas: { coi: { ...gasto } }, por_miembro: filas };
}

function invitador(): Invitador {
  const recientes = lista().map((m) => m.ultima).filter((e): e is Envio => e !== null)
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
