import { describe, expect, it } from 'vitest';

import { paginaDe, palabrasDe, preguntaDe } from './diccionario';
import { faltaTexto } from './pregunta';
import { aPasos } from './roadmap';

const TOKEN = { id: 'token', nombre: 'Token', significado: 'Pedacito de texto.' };

describe('palabrasDe', () => {
  it('deja las que traen la forma y quita lo demás', () => {
    expect(palabrasDe([TOKEN, null, 'x', { id: '../admin', nombre: 'No' }, { id: 'api' }])).toEqual([TOKEN]);
    expect(paginaDe(TOKEN)).toBe('/temario/token');
  });
  it('sin la lista (el back de antes) no hay palabras', () => {
    expect(palabrasDe(undefined)).toEqual([]);
  });
});

describe('preguntaDe', () => {
  it('escribe la pregunta con la palabra de la dirección, lista para mandarse', () => {
    const p = preguntaDe('#/herramientas/pregunta?palabra=Semilla%20(seed)');
    expect(p).toContain('«Semilla (seed)»');
    expect(faltaTexto(p)).toBeNull();
  });
  it('sin palabra, o con una que no es una palabra, no escribe nada', () => {
    expect(preguntaDe('#/herramientas/pregunta')).toBe('');
    expect(preguntaDe(`#/herramientas/pregunta?palabra=${'a'.repeat(61)}`)).toBe('');
  });
});

describe('roadmap', () => {
  it('el paso trae las palabras de su clase', () => {
    const pasos = Array.from({ length: 16 }, (_, j) => ({
      s: Math.floor(j / 4) + 1, t: `Paso ${j + 1}`, m: 10,
      clase: j ? null : { titulo: 'Cómo entiende la IA', curso: 'Flash Básico', url: null, palabras: [TOKEN] },
    }));
    const r = aPasos({ camino: 'desde-cero', pasos }, 'desde-cero')!;
    expect(r[0]!.palabras).toEqual([TOKEN]);
    expect(r[1]!.palabras).toBeUndefined();
  });
});
