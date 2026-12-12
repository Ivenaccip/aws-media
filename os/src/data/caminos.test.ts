import { describe, expect, it } from 'vitest';

import caminosAula from './caminos.json';
import { CAMINOS } from './contenido';

const FUNDAMENTOS = ['Prompting', 'Flash Básico'];

describe('caminos', () => {
  it('salen de caminos.json, en su orden y con sus ids', () => {
    expect(CAMINOS.map((c) => c.id)).toEqual(['desde-cero', 'mi-negocio', 'vender-ia', 'audiencia']);
    expect(CAMINOS.map((c) => c.nm)).toEqual(caminosAula.caminos.map((c) => c.nombre));
  });

  it('cada camino empieza por Fundamentos y trae algo más', () => {
    for (const c of CAMINOS) {
      expect(c.cursos.slice(0, 2)).toEqual(FUNDAMENTOS);
      expect(c.cursos.length).toBeGreaterThan(2);
      expect(new Set(c.cursos).size).toBe(c.cursos.length);
    }
  });

  it('cuatro semanas con tema, que caben en dos renglones del mapa', () => {
    for (const c of CAMINOS) {
      expect(c.sem).toHaveLength(4);
      for (const t of c.sem) {
        expect(t.trim()).toBe(t);
        expect(t.length).toBeGreaterThan(0);
        expect(t.length).toBeLessThanOrEqual(40);
      }
    }
  });

  it('ningún camino trae cursos del tutorial', () => {
    const fuera = ['Empieza aquí', 'Onboarding', 'Onboarding Pro NEO'];
    for (const c of CAMINOS) expect(c.cursos.filter((x) => fuera.includes(x))).toEqual([]);
  });
});
