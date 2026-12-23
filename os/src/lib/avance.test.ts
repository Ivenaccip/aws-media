import { describe, expect, it } from 'vitest';

import { INICIAL, type Estado } from '../state/store';
import { MAX_CORTO, MAX_FICHA, MAX_MARCAS, MAX_PARA, MAX_TEXTO, SELLO, aAvance, deAvance, huella, interpretar, junta, sella, type Avance } from './avance';
import { EJ } from './ficha';

const est = (p: Partial<Estado> = {}): Estado => ({ ...INICIAL, ...p });

describe('aAvance (lo que se sube)', () => {
  it('no manda nombre, correo, plan ni sesión', () => {
    const a = aAvance(est({ sesion: true }));
    expect(Object.keys(a).sort()).toEqual(
      ['armado', 'busca', 'camino', 'cerrados', 'ficha', 'hechos', 'horas', 'misiones', 'nivel', 'para', 'sencillo', 'texto'],
    );
  });

  it('lee la ficha del texto y solo manda lo que tiene algo', () => {
    const a = aAvance(est({ texto: EJ }));
    expect(a.ficha.meta).toBe('Más pedidos sin contestar todo');
    expect(a.ficha.tiempo).toBe('3 horas');
    expect(aAvance(est({ texto: '' })).ficha).toEqual({});
  });

  it('recorta a los topes del back (un tope de más es un 422)', () => {
    const largo = 'x'.repeat(5000);
    const a = aAvance(
      est({
        texto: largo,
        nivel: largo,
        busca: largo,
        para: Array.from({ length: 12 }, (_, i) => `p${i}`),
      }),
    );
    expect(a.texto.length).toBe(MAX_TEXTO);
    expect(a.nivel.length).toBe(MAX_CORTO);
    expect(a.busca.length).toBe(MAX_CORTO);
    expect(a.para.length).toBe(MAX_PARA);
    for (const v of Object.values(a.ficha)) expect(v.length).toBeLessThanOrEqual(MAX_FICHA);
  });

  it('quita repetidos y vacíos de «para»', () => {
    expect(aAvance(est({ para: ['vender', ' vender ', '', 'aprender'] })).para).toEqual(['vender', 'aprender']);
  });

  it('un camino que no existe viaja vacío', () => {
    expect(aAvance(est({ camino: 'mi-negocio' })).camino).toBe('mi-negocio');
    expect(aAvance(est({ camino: '2' })).camino).toBe('');
  });

  it('horas en 1..12 y pasos en 0..16', () => {
    expect(aAvance(est({ horas: 0 })).horas).toBe(1);
    expect(aAvance(est({ horas: 40 })).horas).toBe(12);
    expect(aAvance(est({ hechos: -3 })).hechos).toBe(0);
    expect(aAvance(est({ hechos: 99 })).hechos).toBe(16);
  });

  it('marcas: solo las verdaderas, con llave válida, ordenadas y con tope', () => {
    const a = aAvance(est({ misiones: { b: true, a: true, falsa: false, 'con espacio': true, 'x/y': true } }));
    expect(a.misiones).toEqual({ a: true, b: true });
    expect(Object.keys(a.misiones)).toEqual(['a', 'b']);
    const muchas = Object.fromEntries(Array.from({ length: 80 }, (_, i) => [`m${String(i).padStart(2, '0')}`, true]));
    expect(Object.keys(aAvance(est({ cerrados: muchas })).cerrados).length).toBe(MAX_MARCAS);
  });
});

describe('deAvance (lo que se aplica)', () => {
  it('ida y vuelta conserva lo elegido', () => {
    const e = est({ texto: EJ, para: ['vender'], nivel: 'Lo uso a veces', camino: 'vender-ia', horas: 5, armado: true, hechos: 4, misiones: { m1: true } });
    expect({ ...e, ...deAvance(aAvance(e)) }).toEqual(e);
  });

  it('un camino vacío no pisa el que ya hay', () => {
    const p = deAvance({ ...aAvance(est()), camino: '' });
    expect('camino' in p).toBe(false);
  });

  it('nunca toca sesión, nombre, correo ni plan', () => {
    const p = deAvance(aAvance(est()));
    for (const k of ['sesion', 'nombre', 'correo', 'plan', 'caso']) expect(k in p).toBe(false);
  });
});

describe('junta (sin perder progreso)', () => {
  const base: Avance = { ...aAvance(est()), texto: 'lo de aquí', hechos: 2, armado: false, misiones: { a: true }, cerrados: { [SELLO]: true } };
  const otro: Avance = { ...aAvance(est()), texto: 'lo de allá', hechos: 5, armado: true, misiones: { b: true }, cerrados: { aviso: true, [SELLO]: true } };

  it('lo elegido sale de la base; pasos, armado y marcas se suman', () => {
    const j = junta(base, otro);
    expect(j.texto).toBe('lo de aquí');
    expect(j.hechos).toBe(5);
    expect(j.armado).toBe(true);
    expect(j.misiones).toEqual({ a: true, b: true });
    expect(j.cerrados).toEqual({ aviso: true, [SELLO]: true });
  });

  it('juntar consigo mismo no cambia nada', () => {
    expect(huella(junta(base, base))).toBe(huella(base));
  });

  it('los pasos de otro camino no cuentan: cambiar de camino los vuelve a 0', () => {
    const nuevo: Avance = { ...base, camino: 'mi-negocio', hechos: 0 };
    const viejo: Avance = { ...otro, camino: 'desde-cero', hechos: 7 };
    expect(junta(nuevo, viejo)).toMatchObject({ camino: 'mi-negocio', hechos: 0 });
    // al abrir la sesión, lo guardado manda: un navegador con otro camino no le suma pasos
    expect(junta(viejo, nuevo)).toMatchObject({ camino: 'desde-cero', hechos: 7 });
  });

  it('un camino vacío no separa los pasos', () => {
    expect(junta({ ...base, camino: '' }, { ...otro, camino: 'vender-ia' }).hechos).toBe(5);
  });

  it('lo marcado en la muestra (sin sello) empieza en 0, venga de donde venga', () => {
    const muestra: Avance = { ...otro, hechos: 9, cerrados: { aviso: true } };
    expect(junta(muestra, base)).toMatchObject({ hechos: 2, cerrados: { aviso: true, [SELLO]: true } });
    expect(junta(base, muestra)).toMatchObject({ hechos: 2, cerrados: { aviso: true, [SELLO]: true } });
    expect(junta(muestra, { ...muestra, hechos: 4 }).hechos).toBe(0);
  });
});

describe('sella (los pasos cuentan en el roadmap real)', () => {
  it('sin sello: pasos a 0 y con sello; con sello: igual', () => {
    expect(sella({ hechos: 6, cerrados: { herr: true } })).toEqual({ hechos: 0, cerrados: { herr: true, [SELLO]: true } });
    const ya = { hechos: 6, cerrados: { [SELLO]: true } };
    expect(sella(ya)).toBe(ya);
  });

  it('quien empieza ya trae el sello', () => {
    expect(INICIAL.cerrados[SELLO]).toBe(true);
    expect(aAvance(est()).cerrados).toEqual({ [SELLO]: true });
  });

  it('el sello se queda aunque el tope de marcas esté lleno', () => {
    const muchas = Object.fromEntries(Array.from({ length: 80 }, (_, i) => [`a${String(i).padStart(2, '0')}`, true]));
    const c = aAvance(est({ cerrados: { ...muchas, [SELLO]: true } })).cerrados;
    expect(Object.keys(c).length).toBe(MAX_MARCAS);
    expect(c[SELLO]).toBe(true);
  });
});

describe('huella', () => {
  it('no importa el orden de las llaves', () => {
    const a = aAvance(est({ misiones: { a: true, b: true } }));
    const b: Avance = { ...a, misiones: { b: true, a: true } };
    expect(huella(a)).toBe(huella(b));
  });

  it('cambia si cambia algo', () => {
    const a = aAvance(est());
    expect(huella(a)).not.toBe(huella({ ...a, hechos: a.hechos + 1 }));
  });
});

describe('interpretar (respuestas de /api/os/avance)', () => {
  const guardado = { avance: null, version: 0, actualizado_en: null };

  it('sin JSON o un 404 sin código: no hay API', () => {
    expect(interpretar(200, null, false)).toEqual({ tipo: 'sin_api' });
    expect(interpretar(404, { detail: 'Not Found' }, true)).toEqual({ tipo: 'sin_api' });
  });

  it('200 trae lo guardado', () => {
    expect(interpretar(200, guardado, true)).toEqual({ tipo: 'ok', datos: guardado });
  });

  it('401 es sesión vencida', () => {
    expect(interpretar(401, { detail: { codigo: 'sin_sesion', texto: '…' } }, true)).toEqual({ tipo: 'sin_sesion' });
  });

  it('409 version_vieja trae lo actual para juntarlo', () => {
    const actual = { ...guardado, version: 7 };
    expect(interpretar(409, { detail: { codigo: 'version_vieja', texto: 'Otro equipo guardó.', actual } }, true)).toEqual({ tipo: 'vieja', actual });
  });

  it('lo demás es error con el texto del servidor', () => {
    expect(interpretar(422, { detail: { codigo: 'avance_invalido', texto: 'Algo no cuadra.' } }, true)).toEqual({
      tipo: 'error',
      codigo: 'avance_invalido',
      texto: 'Algo no cuadra.',
    });
    const r = interpretar(503, {}, true);
    expect(r.tipo === 'error' && r.codigo).toBe('http_503');
    expect(r.tipo === 'error' && r.texto.length > 0).toBe(true);
  });
});
