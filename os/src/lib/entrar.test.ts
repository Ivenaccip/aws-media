import { describe, expect, it } from 'vitest';

import { NO_RESPONDE, interpretar, mesDe, sePuedeBuscar, segundosDeEspera, soloDigitos } from './entrar';

describe('interpretar (respuestas de /api/os/entrar)', () => {
  it('sin JSON es que no hay API detrás (Vite solo o un estático)', () => {
    expect(interpretar(200, null, false)).toEqual({ tipo: 'sin_api' });
    expect(interpretar(404, null, false)).toEqual({ tipo: 'sin_api' });
  });

  it('un 200 trae los datos tal cual', () => {
    const datos = { resultados: [{ ref: 'r1', nombre: 'Ana L.', desde: '2026-10' }], mas: false };
    expect(interpretar(200, datos, true)).toEqual({ tipo: 'ok', datos });
  });

  it('un 404 sin código es que el API todavía no trae OS·40', () => {
    expect(interpretar(404, { detail: 'Not Found' }, true)).toEqual({ tipo: 'sin_api' });
  });

  it('un 404 con código es un error de verdad (no_encontrado)', () => {
    const r = interpretar(404, { detail: { codigo: 'no_encontrado', texto: 'Ya no te encontramos.' } }, true);
    expect(r).toEqual({ tipo: 'error', codigo: 'no_encontrado', texto: 'Ya no te encontramos.', extra: {} });
  });

  it('pasa los extras del error (segundos, intentos_restantes, campo)', () => {
    const r = interpretar(429, { detail: { codigo: 'espera', texto: 'Espera un minuto.', segundos: 42 } }, true);
    expect(r).toEqual({ tipo: 'error', codigo: 'espera', texto: 'Espera un minuto.', extra: { segundos: 42 } });
    const r2 = interpretar(400, { detail: { codigo: 'codigo_incorrecto', texto: 'Ese código no es.', intentos_restantes: 2 } }, true);
    expect(r2.tipo === 'error' && r2.extra.intentos_restantes).toBe(2);
    const r3 = interpretar(422, { detail: { codigo: 'clave_debil', texto: 'Le falta un símbolo.', campo: 'clave' } }, true);
    expect(r3.tipo === 'error' && r3.extra.campo).toBe('clave');
  });

  it('sin texto del servidor dice algo propio, nunca vacío', () => {
    const r = interpretar(500, {}, true);
    expect(r).toEqual({ tipo: 'error', codigo: 'http_500', texto: NO_RESPONDE, extra: {} });
  });
});

describe('sePuedeBuscar', () => {
  it('pide 3 letras sin contar espacios', () => {
    expect(sePuedeBuscar('an')).toBe(false);
    expect(sePuedeBuscar(' a n ')).toBe(false);
    expect(sePuedeBuscar('ana')).toBe(true);
    expect(sePuedeBuscar('a n a')).toBe(true);
  });

  it('un correo completo siempre vale', () => {
    expect(sePuedeBuscar('a@b.mx')).toBe(true);
    expect(sePuedeBuscar('a@b')).toBe(true); // 3 letras de todos modos
  });
});

describe('soloDigitos', () => {
  it('limpia espacios y guiones y corta a 6', () => {
    expect(soloDigitos('123 456')).toBe('123456');
    expect(soloDigitos('123-456')).toBe('123456');
    expect(soloDigitos('1234567')).toBe('123456');
    expect(soloDigitos('abc')).toBe('');
  });
});

describe('mesDe', () => {
  it('«2026-10» → «octubre de 2026»', () => {
    expect(mesDe('2026-10')).toBe('octubre de 2026');
    expect(mesDe('2027-01-15')).toBe('enero de 2027');
  });

  it('lo que no se lee queda vacío', () => {
    expect(mesDe(null)).toBe('');
    expect(mesDe(undefined)).toBe('');
    expect(mesDe('2026-13')).toBe('');
    expect(mesDe('octubre')).toBe('');
  });
});

describe('segundosDeEspera', () => {
  it('usa los segundos del 429, redondeados hacia arriba', () => {
    expect(segundosDeEspera({ segundos: 42 })).toBe(42);
    expect(segundosDeEspera({ segundos: 41.2 })).toBe(42);
  });

  it('sin segundos (o basura) espera 60', () => {
    expect(segundosDeEspera({})).toBe(60);
    expect(segundosDeEspera({ segundos: '30' })).toBe(60);
    expect(segundosDeEspera({ segundos: 0 })).toBe(60);
  });
});
