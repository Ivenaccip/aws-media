import { describe, expect, it } from 'vitest';

import { correoDe, esLocal, gruposDe, modoDe, reclamos, segundosDe, veEscenarios } from './sesion';

/** Un JWT de mentira (sin firma que valga: el front no la revisa, la revisa el API). */
function jwt(datos: Record<string, unknown>): string {
  const b64url = (s: string) => Buffer.from(s, 'utf8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64url('{"alg":"none"}')}.${b64url(JSON.stringify(datos))}.firma`;
}

describe('reclamos', () => {
  it('lee la parte del medio, con acentos y sin relleno', () => {
    expect(reclamos(jwt({ email: 'ana@ejemplo.mx', name: 'Ana Líñez', exp: 10 }))).toEqual({ email: 'ana@ejemplo.mx', name: 'Ana Líñez', exp: 10 });
  });

  it('lo que no es un JWT da null', () => {
    expect(reclamos(null)).toBeNull();
    expect(reclamos('')).toBeNull();
    expect(reclamos('nada')).toBeNull();
    expect(reclamos('a.%%%.c')).toBeNull();
    expect(reclamos(`a.${Buffer.from('"texto"').toString('base64')}.c`)).toBeNull();
  });
});

describe('segundosDe', () => {
  it('lo que le queda al token, nunca negativo', () => {
    const t = jwt({ exp: 1_000 });
    expect(segundosDe(t, 400_000)).toBe(600);
    expect(segundosDe(t, 2_000_000)).toBe(0);
  });

  it('sin exp o sin token, 0', () => {
    expect(segundosDe(jwt({}), 0)).toBe(0);
    expect(segundosDe(null, 0)).toBe(0);
  });
});

describe('correoDe', () => {
  it('el correo del token en minúsculas', () => {
    expect(correoDe(jwt({ email: ' Ana@Ejemplo.MX ' }))).toBe('ana@ejemplo.mx');
  });

  it('sin correo, vacío', () => {
    expect(correoDe(jwt({ sub: 'x' }))).toBe('');
    expect(correoDe(undefined)).toBe('');
  });
});

describe('gruposDe', () => {
  it('los grupos de Cognito del token', () => {
    expect(gruposDe(jwt({ 'cognito:groups': ['admin', 'coach'] }))).toEqual(['admin', 'coach']);
  });

  it('sin grupos, o con basura, ninguno', () => {
    expect(gruposDe(jwt({}))).toEqual([]);
    expect(gruposDe(jwt({ 'cognito:groups': 'admin' }))).toEqual([]);
    expect(gruposDe(jwt({ 'cognito:groups': ['admin', 3] }))).toEqual(['admin']);
    expect(gruposDe(null)).toEqual([]);
  });
});

describe('esLocal', () => {
  it('la máquina del dueño', () => {
    for (const h of ['localhost', '127.0.0.1', '::1', '[::1]', 'os.localhost', 'LOCALHOST']) expect(esLocal(h)).toBe(true);
  });

  it('dev y prod no', () => {
    for (const h of ['irremplazables.com', 'dev.irremplazables.com', 'localhost.ejemplo.com', '10.0.0.5']) expect(esLocal(h)).toBe(false);
  });
});

describe('modoDe', () => {
  const cfg = (activo: boolean) => ({ activo, dominio: 'auth.ejemplo.mx', client_id: 'x' });

  it('con Cognito es lo real, en cualquier lado', () => {
    expect(modoDe(cfg(true), false)).toBe('real');
    expect(modoDe(cfg(true), true)).toBe('real');
  });

  it('la muestra, solo en local', () => {
    expect(modoDe(null, true)).toBe('muestra');
    expect(modoDe(cfg(false), true)).toBe('muestra');
  });

  it('fuera de local sin Cognito o sin respuesta: caído, nunca la muestra', () => {
    expect(modoDe(null, false)).toBe('caido');
    expect(modoDe(cfg(false), false)).toBe('caido');
  });
});

describe('veEscenarios', () => {
  it('en la muestra, siempre', () => {
    expect(veEscenarios('muestra', false)).toBe(true);
  });

  it('en lo real, solo el grupo admin', () => {
    expect(veEscenarios('real', true)).toBe(true);
    expect(veEscenarios('real', false)).toBe(false);
  });

  it('caído, nunca', () => {
    expect(veEscenarios('caido', true)).toBe(false);
    expect(veEscenarios('caido', false)).toBe(false);
  });
});
