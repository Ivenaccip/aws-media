import { describe, expect, it } from 'vitest';

import { aConteo, participacion } from './llama';

describe('aConteo', () => {
  it('lee la forma del contrato y ordena las propuestas', () => {
    const c = aConteo({
      abierta: true, cierra: '2027-01-15', total: 5, vistos: 8, conteo: { lama: 2, lami: 1, otro: 2 },
      propuestas: [{ nombre: 'Pelusa', votos: 1 }, { nombre: 'Nube', votos: 2 }],
    });
    expect(c?.propuestas.map((p) => p.nombre)).toEqual(['Nube', 'Pelusa']);
    expect(c?.conteo).toEqual({ lama: 2, lami: 1, otro: 2 });
  });
  it('lo que no trae la forma es null; los números raros valen 0', () => {
    expect(aConteo(null)).toBeNull();
    expect(aConteo({ abierta: 'sí', conteo: {} })).toBeNull();
    const c = aConteo({ abierta: false, conteo: { lama: -3, lami: 'x' }, total: NaN, propuestas: [{ votos: 3 }, { nombre: '<b>x</b>', votos: 1 }] });
    expect(c?.total).toBe(0);
    expect(c?.conteo).toEqual({ lama: 0, lami: 0, otro: 0 });
    // el nombre se guarda tal cual: la pantalla lo pinta como texto
    expect(c?.propuestas).toEqual([{ nombre: '<b>x</b>', votos: 1 }]);
  });
});

describe('participacion', () => {
  it('cuántos de los que vieron la ventana votaron', () => {
    expect(participacion({ total: 3, vistos: 12 })).toBe('25 %');
    expect(participacion({ total: 0, vistos: 0 })).toBe('');
  });
});
