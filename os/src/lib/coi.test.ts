import { describe, expect, it } from 'vitest';

import { COI_MUESTRA } from '../data/muestraCoi';
import {
  claveAleatoria, contadorTexto, esEncabezado, faltanTexto, faltaTexto, MAX_TEXTO, primeraFrase, renuevaDe, textoMostrado, textoTodo,
  type Coi,
} from './coi';
import { interpretar } from './pregunta';

const coi = (o: Partial<Coi>): Coi => ({ contexto: 'C', objetivo: 'O', instrucciones: 'I', completo: 'todo junto', estructura_ok: true, ...o });

describe('lo que se escribe', () => {
  it('pide texto y respeta el tope del servidor', () => {
    expect(faltaTexto('   ')).toBe('Escribe qué necesitas para armar tu COI.');
    expect(faltaTexto('Un guion')).toBeNull();
    expect(faltaTexto('x'.repeat(MAX_TEXTO))).toBeNull();
    expect(faltaTexto('x'.repeat(MAX_TEXTO + 1))).toMatch(/pasa de 2000/);
  });
});

describe('el contador', () => {
  it('dice cuántos quedan hoy', () => {
    expect(contadorTexto(3, 3)).toBe('Te quedan 3 de 3 COI hoy.');
    expect(contadorTexto(1, 3)).toBe('Te queda 1 COI de 3 hoy.');
    expect(contadorTexto(0, 3)).toBe('Ya usaste tus 3 COI de hoy.');
  });

  it('cuánto falta para que se renueven, redondeando los minutos hacia arriba', () => {
    expect(faltanTexto(30)).toBe('Falta menos de 1 min');
    expect(faltanTexto(61)).toBe('Faltan 2 min');
    expect(faltanTexto(3600)).toBe('Faltan 1 h');
    expect(faltanTexto(5 * 3600 + 19 * 60 + 1)).toBe('Faltan 5 h 20 min');
  });

  it('un 429 trae los usos y cuándo se renuevan', () => {
    const r = interpretar(429, { detail: { codigo: 'agotado', texto: 'Ya usaste tus 3 de hoy.', tope: 3, usos: 3, quedan: 0, renueva_en_s: 900, se_renueva: 'x' } });
    expect(r).toMatchObject({ tipo: 'error', codigo: 'agotado', cuenta: { tope: 3, usos: 3, quedan: 0 } });
    expect(r.tipo === 'error' && renuevaDe(r.extra)).toBe(900);
    expect(renuevaDe(undefined)).toBeNull();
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
