import { describe, expect, it } from 'vitest';

import { aPreguntas, diaTxt, filtrar, muestraPreguntas, nombreCobertura, ORDEN, rutaPreguntas, RUTA_ADMIN_PREGUNTAS, sumaCobertura } from './preguntas';

describe('aPreguntas', () => {
  it('lee la forma del servidor', () => {
    const p = aPreguntas({
      total: 7,
      por_cobertura: { alta: 3, parcial: 1, ninguna: 3 },
      por_clase: [{ leccion_id: 'a', titulo: 'A', veces: 1 }, { leccion_id: 'b', titulo: 'B', veces: 4 }],
      preguntas: [{ texto: ' ¿Hola? ', dia: '2026-12-24', cobertura: 'ninguna', clases: [] }],
      siguiente: 'abc',
    });
    expect(p).toEqual({
      total: 7,
      por_cobertura: { alta: 3, parcial: 1, ninguna: 3 },
      por_clase: [{ leccion_id: 'b', titulo: 'B', veces: 4 }, { leccion_id: 'a', titulo: 'A', veces: 1 }],
      preguntas: [{ texto: '¿Hola?', dia: '2026-12-24', cobertura: 'ninguna', clases: [] }],
      siguiente: 'abc',
    });
  });
  it('acepta clases como títulos o como {leccion_id, titulo}', () => {
    const p = aPreguntas({ preguntas: [{ texto: 'x', clases: ['Uno', { leccion_id: 'd2', titulo: 'Dos' }, { leccion_id: 'd3' }, 4, ''] }] });
    expect(p?.preguntas[0]?.clases).toEqual(['Uno', 'Dos', 'd3']);
  });
  it('sin lista de preguntas no es la forma; sin por_cobertura no se inventa', () => {
    expect(aPreguntas({ total: 1 })).toBeNull();
    expect(aPreguntas(null)).toBeNull();
    const p = aPreguntas({ preguntas: [{ texto: '' }, 'hola', { texto: 'sí' }], siguiente: '' });
    expect(p?.por_cobertura).toBeNull();
    expect(p?.preguntas.map((x) => x.texto)).toEqual(['sí']);
    expect(p?.siguiente).toBeNull();
  });
  it('el texto se queda como texto (la pantalla no lo pinta como HTML)', () => {
    expect(aPreguntas({ preguntas: [{ texto: '<img src=x onerror=alert(1)>' }] })?.preguntas[0]?.texto).toBe('<img src=x onerror=alert(1)>');
  });
});

describe('rutaPreguntas', () => {
  it('filtro y página siguiente en la ruta', () => {
    expect(rutaPreguntas('todas')).toBe(RUTA_ADMIN_PREGUNTAS);
    expect(rutaPreguntas('ninguna')).toBe('/api/admin/preguntas?cobertura=ninguna');
    expect(rutaPreguntas('alta', 'c u/r')).toBe('/api/admin/preguntas?cobertura=alta&desde=c+u%2Fr');
  });
  it('si el servidor manda la ruta completa en `siguiente`, se usa tal cual', () => {
    expect(rutaPreguntas('ninguna', '/api/admin/preguntas?cobertura=ninguna&desde=9')).toBe('/api/admin/preguntas?cobertura=ninguna&desde=9');
    expect(rutaPreguntas('todas', 'https://otro.ejemplo/x')).toBe('/api/admin/preguntas?desde=https%3A%2F%2Fotro.ejemplo%2Fx');
  });
});

describe('lo demás', () => {
  it('las que las clases no contestan van primero', () => {
    expect(ORDEN[0]).toBe('ninguna');
  });
  it('filtra por cobertura', () => {
    const ps = [{ texto: 'a', dia: '', cobertura: 'alta', clases: [] }, { texto: 'b', dia: '', cobertura: 'ninguna', clases: [] }];
    expect(filtrar(ps, 'ninguna').map((p) => p.texto)).toEqual(['b']);
    expect(filtrar(ps, 'todas')).toHaveLength(2);
  });
  it('días y nombres', () => {
    expect(diaTxt('2026-12-24')).toBe('24 dic 2026');
    expect(diaTxt('2026-01-05T10:00:00Z')).toBe('5 ene 2026');
    expect(diaTxt('ayer')).toBe('ayer');
    expect(nombreCobertura('ninguna')).toBe('No vienen en las clases');
    expect(nombreCobertura('fuera_de_tema')).toBe('fuera_de_tema');
    expect(nombreCobertura('')).toBe('Sin dato');
  });
  it('la muestra tiene dos páginas para ver «Ver más»', () => {
    const uno = muestraPreguntas('todas', null);
    expect(uno.preguntas).toHaveLength(2);
    expect(uno.siguiente).toBe('muestra-2');
    const dos = muestraPreguntas('todas', uno.siguiente);
    expect(dos.preguntas).toHaveLength(4);
    expect(dos.siguiente).toBeNull();
    expect(muestraPreguntas('ninguna', null).preguntas.every((p) => p.cobertura === 'ninguna')).toBe(true);
  });
  it('la muestra sigue el contrato: total y por_clase con el filtro, por_cobertura sin él', () => {
    const todas = muestraPreguntas('todas', null);
    const alta = muestraPreguntas('alta', null);
    expect(todas.total).toBe(6);
    expect(alta.total).toBe(2);
    expect(alta.por_cobertura).toEqual(todas.por_cobertura);
    expect(alta.por_clase.map((c) => c.titulo).sort()).toEqual(['Estructuras de prompting', 'La ventana de contexto', 'Role prompting']);
    expect(muestraPreguntas('ninguna', null).por_clase).toEqual([]);
  });
  it('el total general sale de por_cobertura', () => {
    expect(sumaCobertura({ alta: 5, parcial: 2, ninguna: 5 })).toBe(12);
    expect(sumaCobertura({ alta: 0, parcial: 0, ninguna: 0 })).toBe(0);
    expect(sumaCobertura(null)).toBeNull();
  });
});
