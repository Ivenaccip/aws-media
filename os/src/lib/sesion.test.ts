import { describe, expect, it } from 'vitest';

import { correoDe, reclamos, segundosDe } from './sesion';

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
