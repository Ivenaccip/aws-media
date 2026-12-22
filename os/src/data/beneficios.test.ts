import { describe, expect, it } from 'vitest';

import { BEN, OFERTA } from './contenido';

// Los dio el dueño el 18 dic 2026: nada de textos de muestra entre corchetes en prod.
describe('beneficios', () => {
  it('Hostinger y Blotato para todos; el Club Anual solo para el anual; sin VPS ni Namecheap', () => {
    expect(BEN.map((b) => [b.t, b.tipo])).toEqual([
      ['Hostinger', 'todos'],
      ['Blotato', 'todos'],
      ['Club Anual Irremplazable', 'anual'],
    ]);
  });

  it('cada uno trae su liga https y su código, y ningún texto de muestra', () => {
    for (const b of BEN) {
      expect(b.url).toMatch(/^https:\/\/[^\s]+$/);
      expect(b.codigo).toMatch(/^[A-Z0-9]+$/);
      for (const v of [b.t, b.k, b.m, b.d]) expect(v).not.toMatch(/\[|\]/);
    }
  });

  it('el plan anual ahorra 4 meses; sin precios, la pantalla no los muestra', () => {
    expect(OFERTA.titulo).toBe('Ahorra 4 meses');
    for (const v of Object.values(OFERTA)) expect(v).not.toMatch(/\[|\]/);
  });
});
