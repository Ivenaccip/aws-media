import { describe, expect, it } from 'vitest';

import { muestra } from '../../data/muestraAdmin';
import { interpretar, ruta } from './api';
import { dia, dolares, estadoMiembro, fechaHora, filtrar, mesesRecientes, nombreMes, resultado } from './formato';
import type { Miembro } from './tipos';

describe('formato', () => {
  it('los dólares van con cuatro decimales y la palabra «dólares»', () => {
    expect(dolares(0.0045)).toBe('$0.0045 dólares');
    expect(dolares(1234.5)).toBe('$1,234.5000 dólares');
    expect(dolares(0)).toBe('$0.0000 dólares');
  });

  it('las horas salen en hora centro, y el texto UTC del servidor se lee con sus 6 decimales', () => {
    expect(fechaHora('2026-12-07 18:00:00.000000')).toBe('7 dic 2026, 12:00');
    expect(fechaHora('2026-12-07 18:00:00')).toBe('7 dic 2026, 12:00');
    // la 01:00 UTC del 1 de enero todavía es 31 de diciembre en México
    expect(fechaHora('2027-01-01 01:30:00.123456')).toBe('31 dic 2026, 19:30');
    expect(fechaHora(null)).toBe('—');
    expect(fechaHora('ayer')).toBe('—');
  });

  it('el ingreso es un día sin hora: no se corre al día anterior', () => {
    expect(dia('2026-10-01 00:00:00.000000')).toBe('1 oct 2026');
    expect(dia(undefined)).toBe('—');
  });

  it('los meses del selector van del actual hacia atrás y cruzan el año', () => {
    expect(mesesRecientes(new Date('2027-01-01T03:00:00Z'), 3)).toEqual(['2027-01', '2026-12', '2026-11']);
    expect(nombreMes('2026-12')).toBe('diciembre 2026');
    expect(nombreMes('raro')).toBe('raro');
  });

  it('el resultado de un envío', () => {
    expect(resultado('enviado')).toEqual({ texto: 'Enviado', tono: 'success' });
    expect(resultado('fallo:InvalidParameterException').texto).toBe('Falló · InvalidParameterException');
    expect(resultado('enviando').tono).toBe('warning');
  });

  it('el estado de un miembro respecto al export', () => {
    expect(estadoMiembro({ estado: null, en_export: false }).texto).toBe('Sin export');
    expect(estadoMiembro({ estado: 'ok', en_export: false }).texto).toBe('Ya no está en el export');
    expect(estadoMiembro({ estado: 'revisar', en_export: true }).texto).toBe('Por revisar');
  });
});

describe('filtros de miembros', () => {
  const lista = muestra.miembros().miembros;

  it('cuentan lo mismo que el resumen del servidor', () => {
    const { resumen } = muestra.miembros();
    expect(filtrar(lista, 'export')).toHaveLength(resumen.en_export);
    expect(filtrar(lista, 'sin_cuenta')).toHaveLength(resumen.sin_cuenta);
    expect(filtrar(lista, 'nunca')).toHaveLength(resumen.nunca_invitados);
    expect(filtrar(lista, 'revisar')).toHaveLength(resumen.revisar);
    expect(filtrar(lista, 'todos')).toHaveLength(resumen.total);
    expect(filtrar(lista, 'fuera')).toHaveLength(resumen.total - resumen.en_export);
  });

  it('la búsqueda ignora acentos y mayúsculas, por correo o por nombre', () => {
    const m = (correo: string, nombre: string): Miembro => ({
      correo, nombre, plan: null, categoria: null, precio: null, ingreso: null, estado: 'ok', en_export: true,
      tiene_cuenta: false, creado: null, enviados: 0, ultima: null,
    });
    const gente = [m('maria@ejemplo.com', 'María Pérez'), m('beto@ejemplo.com', 'Beto')];
    expect(filtrar(gente, 'todos', 'PÉREZ').map((x) => x.correo)).toEqual(['maria@ejemplo.com']);
    expect(filtrar(gente, 'todos', 'beto@').map((x) => x.correo)).toEqual(['beto@ejemplo.com']);
    expect(filtrar(gente, 'todos', '  ')).toHaveLength(2);
  });
});

describe('la muestra', () => {
  it('se parece a lo real: el total de costos es la suma de las herramientas', () => {
    const c = muestra.costos('2026-11');
    expect(c.mes).toBe('2026-11');
    const suma = Object.values(c.herramientas).reduce((a, h) => a + h.usd, 0);
    expect(c.total.usd).toBeCloseTo(suma, 6);
    expect(c.total.llamadas).toBe(c.por_miembro.reduce((a, m) => a + m.llamadas, 0));
    expect(c.por_miembro.map((m) => m.usd)).toEqual([...c.por_miembro.map((m) => m.usd)].sort((a, b) => b - a));
  });

  it('usa correos de ejemplo, no de gente real', () => {
    const correos = [
      ...muestra.miembros().miembros.map((m) => m.correo),
      ...muestra.costos('2026-12').por_miembro.map((m) => m.correo ?? ''),
      ...muestra.invitador().recientes.map((e) => e.correo),
    ].filter(Boolean);
    expect(correos.length).toBeGreaterThan(5);
    for (const c of correos) expect(c.endsWith('@ejemplo.com')).toBe(true);
  });
});

describe('el cliente', () => {
  const m = muestra.costos('2026-12');

  it('arma la ruta de cada vista', () => {
    expect(ruta('costos', '2026-12')).toBe('/api/admin/panel/costos?mes=2026-12');
    expect(ruta('costos')).toBe('/api/admin/panel/costos');
    expect(ruta('miembros')).toBe('/api/admin/panel/miembros');
  });

  it('200 es lo real', () => {
    expect(interpretar(200, { mes: '2026-12' }, m)).toEqual({ tipo: 'real', datos: { mes: '2026-12' } });
  });

  it('a quien no es admin no se le enseña ni la muestra', () => {
    const r = interpretar(403, { detail: { codigo: 'no_admin', texto: 'Solo para administradores' } }, m);
    expect(r).toEqual({ tipo: 'error', motivo: 'Solo para administradores' });
  });

  it('sin sesión pide entrar', () => {
    expect(interpretar(401, { detail: 'Inicia sesión para continuar' }, m).tipo).toBe('error');
  });

  it('un entorno que todavía lee Aurora enseña la muestra con el aviso del servidor', () => {
    const r = interpretar(503, { detail: { codigo: 'no_nube', texto: 'Todavía no.' } }, m);
    expect(r).toEqual({ tipo: 'muestra', datos: m, motivo: 'Todavía no.' });
  });

  it('si DynamoDB falló es un error, no la muestra', () => {
    const r = interpretar(503, { detail: { codigo: 'no_disponible', texto: 'No pudo.' } }, m);
    expect(r).toEqual({ tipo: 'error', motivo: 'No pudo.' });
    expect(interpretar(500, null, m).tipo).toBe('error');
  });
});
