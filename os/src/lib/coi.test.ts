import { describe, expect, it } from 'vitest';

import { COI_MUESTRA } from '../data/muestraCoi';
import {
  claveAleatoria, esEncabezado, faltaTexto, MAX_TEXTO, primeraFrase, textoMostrado, textoTodo,
  type Coi,
} from './coi';

const coi = (o: Partial<Coi>): Coi => ({ contexto: 'C', objetivo: 'O', instrucciones: 'I', completo: 'todo junto', estructura_ok: true, ...o });

describe('lo que se escribe', () => {
  it('pide texto y respeta el tope del servidor', () => {
    expect(faltaTexto('   ')).toBe('Escribe qué necesitas para armar tu COI.');
    expect(faltaTexto('Un guion')).toBeNull();
    expect(faltaTexto('x'.repeat(MAX_TEXTO))).toBeNull();
    expect(faltaTexto('x'.repeat(MAX_TEXTO + 1))).toMatch(/pasa de 2000/);
  });
});

describe('lo que se copia y se guarda', () => {
  it('los tres bloques con su encabezado, en el idioma del COI', () => {
    expect(textoTodo(coi({}), 'es')).toBe('#CONTEXTO\nC\n\n#OBJETIVO\nO\n\n#INSTRUCCIONES\nI');
    expect(textoTodo(coi({}), 'en')).toBe('#CONTEXT\nC\n\n#OBJECTIVE\nO\n\n#INSTRUCTIONS\nI');
  });

  it('sin estructura se copia lo que respondió el modelo', () => {
    expect(textoTodo(coi({ estructura_ok: false, completo: '  todo junto  ' }), 'es')).toBe('todo junto');
  });

  it('lo que se ve pierde las negritas, salvo dentro de un bloque de código', () => {
    const c = coi({ instrucciones: '**Usa** esto\n```\nf(**kwargs)\n```' });
    expect(textoMostrado(c, 'es')).toContain('Usa esto\n```\nf(**kwargs)\n```');
    expect(esEncabezado(' #OBJETIVO ')).toBe(true);
    expect(esEncabezado('#OTRA')).toBe(false);
  });

  it('el título que se propone es la primera frase del objetivo, de hasta 80 caracteres', () => {
    expect(primeraFrase(coi({ objetivo: '**Escribir un guion** para Instagram. Con tres ideas.' }))).toBe('Escribir un guion para Instagram');
    expect(primeraFrase(COI_MUESTRA.coi)).toBe('Escribir un guion de 30 segundos para presentar el café nuevo de la temporada…');
    const largo = coi({ objetivo: `**${'palabra '.repeat(20)}**. Otra.` });
    const t = primeraFrase(largo);
    expect(Array.from(t).length).toBeLessThanOrEqual(80);
    expect(t.endsWith('…')).toBe(true);
  });

  it('cada intento de guardar lleva su propia clave de 32 hex', () => {
    const a = claveAleatoria();
    expect(a).toMatch(/^[0-9a-f]{32}$/);
    expect(claveAleatoria()).not.toBe(a);
  });
});
