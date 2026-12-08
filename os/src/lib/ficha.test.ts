import { describe, expect, it } from 'vitest';

import { afinidad, deduce, EJ, EJEMPLOS, lee } from './ficha';
import { pieza, semanaDe } from './mapa';
import { proximas, sesionesDe } from './sesiones';

describe('lee (Cuéntanos → 4 datos)', () => {
  it('saca los cuatro datos del ejemplo con sus overrides', () => {
    const r = lee(EJ);
    expect(r.f.meta).toBe('Más pedidos sin contestar todo');
    expect(r.f.hoy).toBe('Vendo pasteles por encargo y uso ChatGPT a veces');
    expect(r.f.tiempo).toBe('3 horas');
    expect(r.horas).toBe(3);
    expect(r.dias).toEqual(['Mar', 'Jue', 'Sáb']);
    expect(r.f.freno.toLowerCase()).toContain('no sé por dónde empezar');
  });

  it('no inventa: un texto vacío deja todo vacío', () => {
    const r = lee('');
    expect(r.f.meta).toBe('');
    expect(r.f.hoy).toBe('');
    expect(r.f.freno).toBe('');
    expect(r.horas).toBe(0);
  });

  it('lee las horas de cada ejemplo rotativo', () => {
    const horas = EJEMPLOS.map(([, t]) => lee(t).horas);
    expect(horas).toEqual([3, 2, 4, 1]);
  });
});

describe('deduce (paso 2 · tres preguntas marcadas)', () => {
  it('marca nivel y para desde lo que dijo la persona', () => {
    const d = deduce(EJ);
    expect(d.nivel).toBe('La uso a veces');
    expect(d.fuente.nivel).toBe('tuyo');
    expect(d.para).toContain('Para mi negocio');
    expect(d.busca).toBe('Ahorrar tiempo en mi trabajo');
    expect(d.fuente.busca).toBe('ded');
  });

  it('sin pistas usa valores por defecto con su fuente', () => {
    const d = deduce('Hola');
    expect(d.nivel).toBe('La uso a veces');
    expect(d.fuente.nivel).toBe('ded');
    expect(d.para).toEqual(['Para mi trabajo actual']);
    expect(d.fuente.busca).toBe('sk');
  });

  it('el ejemplo de «Aprender las bases» recomienda el camino principiante', () => {
    const t = EJEMPLOS[3]![1];
    const d = deduce(t);
    expect(d.nivel).toBe('Empiezo de cero');
    expect(d.busca).toBe('Aprender las bases');
    expect(afinidad(d).rec).toBe(0);
  });

  it('el ejemplo de los pasteles recomienda el camino de negocio', () => {
    const a = afinidad(deduce(EJ));
    expect(a.rec).toBe(1);
    expect(a.pct.every((p) => p >= 40 && p <= 96)).toBe(true);
  });
});

describe('mapa y sesiones', () => {
  it('cada pieza del rompecabezas es un trazo cerrado', () => {
    for (let i = 0; i < 16; i++) {
      const d = pieza(i);
      expect(d.startsWith('M')).toBe(true);
      expect(d.trim().endsWith('Z')).toBe(true);
    }
  });

  it('la semana sale del avance (4 pasos por semana, tope 4)', () => {
    expect(semanaDe(0)).toBe(1);
    expect(semanaDe(4)).toBe(2);
    expect(semanaDe(15)).toBe(4);
    expect(semanaDe(16)).toBe(4);
  });

  it('el 15 hay masterclass y en Navidad no hay sesiones', () => {
    expect(sesionesDe(new Date(2026, 11, 15)).some((s) => s.tipo === 'mc')).toBe(true);
    expect(sesionesDe(new Date(2026, 11, 25))).toEqual([]);
    expect(proximas(3, new Date(2026, 11, 3, 9))).toHaveLength(3);
  });
});
