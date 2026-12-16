import { describe, expect, it } from 'vitest';

import caminosAula from './caminos.json';
import { CAMINO_INICIAL, CAMINOS, caminoDe, idCamino } from './contenido';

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

  it('el estado guarda el id: caminoDe lo encuentra y un id que ya no existe cae en el primero', () => {
    for (const c of CAMINOS) expect(caminoDe(c.id)).toBe(c);
    expect(CAMINO_INICIAL).toBe('desde-cero');
    expect(caminoDe('ya-no-existe')).toBe(CAMINOS[0]);
  });

  it('traduce el número que guardaba el navegador hasta el 12 dic 2026', () => {
    expect([0, 1, 2, 3].map(idCamino)).toEqual(['desde-cero', 'mi-negocio', 'vender-ia', 'audiencia']);
    expect(idCamino('vender-ia')).toBe('vender-ia');
    for (const raro of [7, -1, 1.5, 'otro', null, undefined, {}]) expect(idCamino(raro)).toBe(CAMINO_INICIAL);
  });
});
