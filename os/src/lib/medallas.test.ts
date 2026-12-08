import { describe, expect, it } from 'vitest';

import { MEDALLAS } from '../data/contenido';
import { INICIAL } from '../state/store';
import { avance, faltaTxt, masCerca, medallas, nivelDe } from './medallas';

const coi = MEDALLAS.find((m) => m.k === 'coi')!; // niveles 1, 5, 15, 40

describe('medallas por nivel', () => {
  it('la lista de muestra es válida: 6, sin claves repetidas, umbrales que suben', () => {
    expect(MEDALLAS).toHaveLength(6);
    expect(new Set(MEDALLAS.map((m) => m.k)).size).toBe(6);
    for (const m of MEDALLAS) {
      expect(m.niveles[0]).toBeGreaterThan(0);
      for (let i = 1; i < 4; i++) expect(m.niveles[i]!).toBeGreaterThan(m.niveles[i - 1]!);
    }
  });

  it('nivelDe cuenta los umbrales alcanzados, con el borde incluido', () => {
    expect(nivelDe(0, coi.niveles)).toBe(0);
    expect(nivelDe(1, coi.niveles)).toBe(1);
    expect(nivelDe(4, coi.niveles)).toBe(1);
    expect(nivelDe(5, coi.niveles)).toBe(2);
    expect(nivelDe(15, coi.niveles)).toBe(3);
    expect(nivelDe(40, coi.niveles)).toBe(4);
    expect(nivelDe(999, coi.niveles)).toBe(4);
  });

  it('avance dice cuánto falta y el avance dentro del tramo', () => {
    const a = avance(coi, 3); // bronce, rumbo a plata (5)
    expect(a.nivel).toBe(1);
    expect(a.meta).toBe(5);
    expect(a.falta).toBe(2);
    expect(a.pct).toBeCloseTo(0.5);
    expect(faltaTxt(a)).toBe('Te faltan 2 COIs armados para plata');
    expect(faltaTxt(avance(coi, 4))).toBe('Te falta 1 COI armado para plata');
  });

  it('diamante es el tope y apagada dice cómo empezar', () => {
    const d = avance(coi, 41);
    expect(d).toMatchObject({ nivel: 4, meta: null, falta: 0, pct: 1 });
    expect(faltaTxt(d)).toBe('Nivel máximo: diamante');
    expect(faltaTxt(avance(coi, 0))).toBe('Arma tu primer COI');
  });

  it('una cuenta nueva tiene todas apagadas y la más cercana es la primera', () => {
    const av = medallas(INICIAL);
    expect(av.every((a) => a.nivel === 0)).toBe(true);
    expect(masCerca(av)?.m.k).toBe('coi');
  });

  it('con la temporada avanzada se encienden y masCerca elige la de mayor avance', () => {
    const av = medallas({ ...INICIAL, armado: true, hechos: 9 });
    expect(av.filter((a) => a.nivel > 0).length).toBeGreaterThanOrEqual(4);
    const c = masCerca(av)!;
    expect(av.filter((a) => a.nivel < 4).every((a) => a.pct <= c.pct)).toBe(true);
  });

  it('al cerrar la temporada la muestra enseña los cuatro niveles', () => {
    const av = medallas({ ...INICIAL, armado: true, hechos: 16 });
    expect(new Set(av.map((a) => a.nivel))).toEqual(new Set([1, 2, 3, 4]));
  });
});
