import { describe, expect, it } from 'vitest';

import { muestra } from '../../data/muestraAdmin';
import { interpretar, ruta } from './api';
import {
  cifraMetrica, dia, diaCorto, diasConEtiqueta, dolares, eje, estadoMiembro, fechaHora, filtrar, marcaEje, mesesRecientes, nombreHerramienta,
  nombreMes, resultado,
} from './formato';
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

  it('el nombre de cada herramienta en el selector', () => {
    expect(nombreHerramienta('coi')).toBe('COI');
    expect(nombreHerramienta('imagen')).toBe('Imagen');
    expect(nombreHerramienta('copia_estilos')).toBe('Copia estilos');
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

describe('la gráfica día a día', () => {
  it('el eje va de 0 a un tope redondo, en pasos de 1, 2, 2.5 o 5', () => {
    expect(eje(0.0174, false)).toEqual([0, 0.005, 0.01, 0.015, 0.02]);
    expect(eje(13, true)).toEqual([0, 5, 10, 15]);
    expect(eje(100, true)).toEqual([0, 25, 50, 75, 100]);
    expect(eje(0.9, false)).toEqual([0, 0.25, 0.5, 0.75, 1]);
  });

  it('los conteos van en enteros aunque sean pocos', () => {
    expect(eje(2, true)).toEqual([0, 1, 2]);
    expect(eje(1, true)).toEqual([0, 1]);
    for (const v of eje(7, true)) expect(Number.isInteger(v)).toBe(true);
  });

  it('sin datos el eje no se cae', () => {
    expect(eje(0, true)).toEqual([0, 1]);
    expect(eje(0, false)).toEqual([0, 0.001]);
  });

  it('el tope siempre alcanza al máximo', () => {
    for (const max of [0.0001, 0.0031, 0.07, 3, 17, 99, 101, 1234]) {
      const m = eje(max, max >= 1);
      expect(m[m.length - 1]).toBeGreaterThanOrEqual(max);
      expect(m[0]).toBe(0);
    }
  });

  it('las marcas del eje y las cifras', () => {
    expect(marcaEje('usd', 0.005)).toBe('$0.005');
    expect(marcaEje('usd', 0)).toBe('$0');
    expect(marcaEje('llamadas', 1200)).toBe('1,200');
    expect(cifraMetrica('usd', 0.0674)).toBe('$0.0674 dólares');
    expect(cifraMetrica('miembros', 4)).toBe('4');
  });

  it('los días: «7 dic», y el 1 más cada 5 (cada 10 si no cabe)', () => {
    expect(diaCorto('2026-12-07')).toBe('7 dic');
    expect(diasConEtiqueta(31, 600)).toEqual([1, 5, 10, 15, 20, 25, 30]);
    expect(diasConEtiqueta(31, 250)).toEqual([1, 10, 20, 30]);
    expect(diasConEtiqueta(28, 600)).toEqual([1, 5, 10, 15, 20, 25]);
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
  const HOY = new Date('2026-12-07T18:00:00Z');

  it('se parece a lo real: el total de costos es la suma de las herramientas', () => {
    const c = muestra.costos('2026-11', HOY);
    expect(c.mes).toBe('2026-11');
    const suma = Object.values(c.herramientas).reduce((a, h) => a + h.usd, 0);
    expect(c.total.usd).toBeCloseTo(suma, 6);
    expect(c.total.llamadas).toBe(c.por_miembro.reduce((a, m) => a + m.llamadas, 0));
    expect(c.por_miembro.map((m) => m.usd)).toEqual([...c.por_miembro.map((m) => m.usd)].sort((a, b) => b - a));
  });

  it('el mes es la suma de sus días, y cada miembro de sus llamadas', () => {
    const c = muestra.costos('2026-11', HOY);
    expect(c.dias).toHaveLength(30);
    expect(c.dias.reduce((a, d) => a + d.llamadas, 0)).toBe(c.total.llamadas);
    expect(c.dias.reduce((a, d) => a + d.sin_precio, 0)).toBe(c.total.sin_precio);
    expect(c.dias.reduce((a, d) => a + d.usd, 0)).toBeCloseTo(c.total.usd, 5);
    expect(c.por_persona.reduce((a, p) => a + p.usd, 0)).toBeCloseTo(c.total.usd, 5);
    for (const d of c.dias) expect(d.miembros).toBeLessThanOrEqual(c.total.miembros);
  });

  it('el costo por miembro va del uso más reciente al más viejo', () => {
    const ult = muestra.costos('2026-11', HOY).por_persona.map((p) => p.ultima ?? '');
    expect(ult).toEqual([...ult].sort().reverse());
  });

  it('el mes en curso no tiene llamadas en el futuro, y un mes futuro está vacío', () => {
    const c = muestra.costos('2026-12', HOY);
    expect(c.dias).toHaveLength(31);
    expect(c.dias.slice(7).every((d) => d.llamadas === 0)).toBe(true);
    expect(c.total.llamadas).toBeGreaterThan(0);
    expect(muestra.costos('2027-01', HOY).total.llamadas).toBe(0);
  });

  it('trae las herramientas del selector y filtra como el servidor', () => {
    const todas = muestra.costos('2026-11', HOY);
    expect(todas.herramienta).toBeNull();
    expect(todas.opciones).toEqual(['coi']);
    // la muestra solo tiene COI: filtrar por COI es lo mismo, y por otra son ceros
    expect({ ...muestra.costos('2026-11', HOY, 'coi'), herramienta: null }).toEqual(todas);
    const otra = muestra.costos('2026-11', HOY, 'imagen');
    expect(otra.herramienta).toBe('imagen');
    expect(otra.total).toEqual({ usd: 0, llamadas: 0, sin_precio: 0, miembros: 0 });
    expect(otra.por_persona).toEqual([]);
    expect(otra.dias).toHaveLength(30);
    expect(otra.opciones).toEqual(['coi']);
  });

  it('es la misma cada vez que se abre el mes', () => {
    expect(muestra.costos('2026-10', HOY)).toEqual(muestra.costos('2026-10', HOY));
  });

  it('usa correos de ejemplo, no de gente real', () => {
    const correos = [
      ...muestra.miembros().miembros.map((m) => m.correo),
      ...muestra.costos('2026-11', HOY).por_persona.map((m) => m.correo ?? ''),
      ...muestra.invitador().recientes.map((e) => e.correo),
    ].filter(Boolean);
    expect(correos.length).toBeGreaterThan(5);
    for (const c of correos) expect(c.endsWith('@ejemplo.com')).toBe(true);
  });
});

describe('el cliente', () => {
  const m = muestra.costos('2026-12');

  it('arma la ruta de cada vista', () => {
    expect(ruta('costos', { mes: '2026-12' })).toBe('/api/admin/panel/costos?mes=2026-12');
    expect(ruta('costos', { mes: '2026-12', herramienta: 'coi' })).toBe('/api/admin/panel/costos?mes=2026-12&herramienta=coi');
    expect(ruta('costos', { herramienta: '' })).toBe('/api/admin/panel/costos');
    expect(ruta('costos')).toBe('/api/admin/panel/costos');
    expect(ruta('miembros')).toBe('/api/admin/panel/miembros');
    expect(ruta('miembros', { mes: '2026-12' })).toBe('/api/admin/panel/miembros');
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

  it('un entorno con API que todavía lee Aurora es un error, nunca la muestra (la pantalla ya no avisa)', () => {
    const r = interpretar(503, { detail: { codigo: 'no_nube', texto: 'Todavía no.' } }, m);
    expect(r).toEqual({ tipo: 'error', motivo: 'Todavía no.' });
  });

  it('sin API detrás (404) sí es la muestra', () => {
    expect(interpretar(404, null, m).tipo).toBe('muestra');
  });

  it('si DynamoDB falló es un error, no la muestra', () => {
    const r = interpretar(503, { detail: { codigo: 'no_disponible', texto: 'No pudo.' } }, m);
    expect(r).toEqual({ tipo: 'error', motivo: 'No pudo.' });
    expect(interpretar(500, null, m).tipo).toBe('error');
  });
});
