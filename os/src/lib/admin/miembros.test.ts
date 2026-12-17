import { afterEach, describe, expect, it, vi } from 'vitest';

import { muestra } from '../../data/muestraAdmin';
import { diaDe, estadoCuenta, estadoSkool, filtrar, FILTROS } from './formato';
import { accionDe, cambiarCuenta, CONFIRMA } from './miembros';
import type { AvisosSkool } from './tipos';

const NADA: AvisosSkool = { entro: null, se_fue: null, cancela: null, acceso_termina: null, regreso: null, tarjeta: null };

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('lo que avisó Skool', () => {
  it('el día va en hora centro', () => {
    // 8 dic 2026, 03:00 UTC: todavía es 7 de diciembre en hora centro
    expect(diaDe('2026-12-08 03:00:00.000000')).toBe('7 dic 2026');
    expect(diaDe(null)).toBe('—');
    expect(diaDe('ayer')).toBe('—');
  });

  it('sin avisos no dice nada', () => {
    expect(estadoSkool(NADA)).toBeNull();
    expect(estadoSkool({ ...NADA, se_fue: 'no es fecha' })).toBeNull();
  });

  it('cada aviso, con su día', () => {
    expect(estadoSkool({ ...NADA, se_fue: '2026-12-10 18:00:00.000000' })).toEqual({ texto: 'Se fue de Skool · 10 dic 2026', tono: 'warning' });
    expect(estadoSkool({ ...NADA, tarjeta: '2026-12-10 18:00:00.000000' })).toEqual({ texto: 'Tarjeta rechazada · 10 dic 2026', tono: 'warning' });
    expect(estadoSkool({ ...NADA, regreso: '2026-12-10 18:00:00.000000' })).toEqual({ texto: 'Regresó · 10 dic 2026', tono: 'success' });
    expect(estadoSkool({ ...NADA, cancela: '2026-12-10 18:00:00.000000' })).toEqual({ texto: 'Canceló · 10 dic 2026', tono: 'soft' });
    expect(estadoSkool({ ...NADA, cancela: '2026-12-10 18:00:00.000000', acceso_termina: '2027-01-10 18:00:00.000000' }))
      .toEqual({ texto: 'Canceló · acceso hasta 10 ene 2027', tono: 'soft' });
  });

  it('«entró por StickyHive» solo mientras el CSV vigente sea de antes del alta', () => {
    const entro = { ...NADA, entro: '2026-12-16 18:00:00.000000' };
    expect(estadoSkool(entro)).toEqual({ texto: 'Entró por StickyHive · 16 dic 2026', tono: 'soft' });
    expect(estadoSkool(entro, '2026-12-14 10:00:00.000000')?.texto).toBe('Entró por StickyHive · 16 dic 2026');
    expect(estadoSkool(entro, '2026-12-17 10:00:00.000000')).toBeNull();
    // se fue antes y volvió a entrar: gana la entrada
    expect(estadoSkool({ ...entro, se_fue: '2026-12-10 18:00:00.000000' })?.texto).toBe('Entró por StickyHive · 16 dic 2026');
  });

  it('gana el aviso más nuevo', () => {
    const cancelaYSeVa = { ...NADA, cancela: '2026-12-01 18:00:00.000000', se_fue: '2026-12-10 18:00:00.000000' };
    expect(estadoSkool(cancelaYSeVa)?.texto).toBe('Se fue de Skool · 10 dic 2026');
    expect(estadoSkool({ ...cancelaYSeVa, regreso: '2026-12-12 18:00:00.000000' })?.texto).toBe('Regresó · 12 dic 2026');
    expect(estadoSkool({ ...NADA, regreso: '2026-12-01 18:00:00.000000', tarjeta: '2026-12-05 18:00:00.000000' })?.texto)
      .toBe('Tarjeta rechazada · 5 dic 2026');
  });
});

describe('la cuenta y su botón', () => {
  it('sin conectar, activa o suspendida', () => {
    expect(estadoCuenta({ tiene_cuenta: false, suspendido_en: null })).toEqual({ texto: 'Sin conectar', tono: 'line' });
    expect(estadoCuenta({ tiene_cuenta: true, suspendido_en: null })).toEqual({ texto: 'Tiene cuenta', tono: 'success' });
    expect(estadoCuenta({ tiene_cuenta: true, suspendido_en: '2026-12-16 18:00:00.000000' }).texto).toBe('Suspendida · 16 dic 2026');
  });

  it('solo una baja se suspende, y solo una suspendida se reactiva', () => {
    expect(accionDe({ tiene_cuenta: true, suspendido_en: null, baja: true })).toBe('suspender');
    expect(accionDe({ tiene_cuenta: true, suspendido_en: null, baja: false })).toBeNull();
    expect(accionDe({ tiene_cuenta: true, suspendido_en: '2026-12-16 18:00:00.000000', baja: false })).toBe('reactivar');
    expect(accionDe({ tiene_cuenta: false, suspendido_en: null, baja: true })).toBeNull();
  });

  it('la confirmación dice qué pasa con sus datos', () => {
    expect(CONFIRMA.suspender.pregunta('Ana')).toBe('¿Suspender la cuenta de Ana?');
    expect(CONFIRMA.suspender.explica).toContain('No se borra nada');
    expect(CONFIRMA.reactivar.listo('Ana')).toBe('La cuenta de Ana está activa otra vez.');
  });
});

describe('«Bajas por revisar»', () => {
  it('es un filtro del panel', () => {
    expect(FILTROS.map(([f]) => f)).toContain('bajas');
    expect(FILTROS.find(([f]) => f === 'bajas')?.[1]).toBe('Bajas por revisar');
  });

  it('la muestra trae un alta de StickyHive que el CSV todavía no trae', () => {
    const { miembros, vigente_desde } = muestra.miembros(new Date('2026-12-07T18:00:00Z'));
    const lucia = miembros.find((m) => m.correo === 'lucia@ejemplo.com')!;
    expect(estadoSkool(lucia.skool, vigente_desde)?.texto).toBe('Entró por StickyHive · 7 dic 2026');
  });

  it('la muestra trae una baja por revisar y una suspendida', () => {
    const { miembros, resumen } = muestra.miembros(new Date('2026-12-07T18:00:00Z'));
    expect(filtrar(miembros, 'bajas').map((m) => m.correo)).toEqual(['camila@ejemplo.com']);
    expect(resumen.bajas).toBe(1);
    const marisol = miembros.find((m) => m.correo === 'marisol@ejemplo.com')!;
    expect(accionDe(marisol)).toBe('reactivar');
    expect(estadoSkool(marisol.skool)?.texto).toMatch(/^Se fue de Skool/);
  });
});

describe('el cliente', () => {
  it('manda el correo en el cuerpo, nunca en la ruta', async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ estado: 'suspendida', anotado: true }), { status: 200, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', f);
    expect(await cambiarCuenta('suspender', 'ana@ejemplo.com')).toEqual({ estado: 'suspendida', anotado: true });
    const [ruta, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(ruta).toBe('/api/admin/miembros/suspender');
    expect(ruta).not.toContain('ana');
    expect(init.method).toBe('POST');
    expect(JSON.parse(init.body as string)).toEqual({ correo: 'ana@ejemplo.com' });
  });

  it('el error del servidor llega con su texto', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: { codigo: 'eres_tu', texto: 'No puedes suspender tu propia cuenta.' } }), { status: 422, headers: { 'content-type': 'application/json' } })));
    await expect(cambiarCuenta('suspender', 'yo@ejemplo.com')).rejects.toThrow('No puedes suspender tu propia cuenta.');
  });
});
