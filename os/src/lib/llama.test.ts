import { describe, expect, it } from 'vitest';

import { aEstado, cierreTxt, debeSalir, faltaParaVotar, interpretar, nombreDe, nombreDelVoto, votoMuestra, type EstadoLlama } from './llama';

const BASE: EstadoLlama = { abierta: true, visto: false, voto: null, insignia: false, cierra: '2027-01-15' };

describe('aEstado', () => {
  it('lee la forma del contrato', () => {
    expect(aEstado({ abierta: true, visto: false, voto: null, insignia: false, cierra: '2027-01-15' })).toEqual(BASE);
    expect(aEstado({ ...BASE, voto: { opcion: 'otro', nombre: 'Pelusa' }, insignia: true })?.voto).toEqual({ opcion: 'otro', nombre: 'Pelusa' });
  });
  it('rechaza lo que no trae la forma', () => {
    expect(aEstado(null)).toBeNull();
    expect(aEstado({ abierta: 'sí', visto: false, insignia: false })).toBeNull();
    expect(aEstado({ ...BASE, voto: { opcion: 'llamita', nombre: 'x' } })).toBeNull();
    expect(aEstado({ ...BASE, voto: 'Lama' })).toBeNull();
  });
});

describe('el voto', () => {
  it('pide elegir y, con «otro», escribir de 1 a 20 caracteres', () => {
    expect(faltaParaVotar(null, '')).toBe('Elige un nombre.');
    expect(faltaParaVotar('lama', '')).toBeNull();
    expect(faltaParaVotar('otro', '   ')).toBe('Escribe tu propuesta.');
    expect(faltaParaVotar('otro', 'Pelusa')).toBeNull();
    expect(faltaParaVotar('otro', 'a'.repeat(20))).toBeNull();
    expect(faltaParaVotar('otro', 'a'.repeat(21))).toMatch(/20 caracteres/);
    // un emoji vale uno, como en el servidor
    expect(faltaParaVotar('otro', '🦙'.repeat(20))).toBeNull();
  });
  it('manda el nombre limpio', () => {
    expect(nombreDe('lama', 'x')).toBe('Lama');
    expect(nombreDe('lami', '')).toBe('Lami');
    expect(nombreDe('otro', '  Doña   Pelusa ')).toBe('Doña Pelusa');
    expect(nombreDelVoto({ opcion: 'lami', nombre: '' })).toBe('Lami');
  });
});

describe('debeSalir', () => {
  const si = { estado: BASE, armado: true, yaSalio: false, otraVentana: false };
  it('sale abierta, sin ver y con el roadmap armado', () => {
    expect(debeSalir(si)).toBe(true);
  });
  it('no sale si algo de eso falta', () => {
    expect(debeSalir({ ...si, estado: null })).toBe(false);
    expect(debeSalir({ ...si, estado: { ...BASE, visto: true } })).toBe(false);
    expect(debeSalir({ ...si, estado: { ...BASE, abierta: false } })).toBe(false);
    expect(debeSalir({ ...si, armado: false })).toBe(false);
    expect(debeSalir({ ...si, yaSalio: true })).toBe(false);
    expect(debeSalir({ ...si, otraVentana: true })).toBe(false);
  });
});

describe('cierreTxt', () => {
  it('escribe el día de cierre', () => {
    expect(cierreTxt('2027-01-15')).toBe('15 de enero');
    expect(cierreTxt('2027-01-15T23:59:59-06:00')).toBe('15 de enero');
    expect(cierreTxt('')).toBe('');
    expect(cierreTxt('mañana')).toBe('');
  });
});

describe('interpretar', () => {
  it('200 con la forma → ok; sin la forma → error', () => {
    expect(interpretar(200, BASE, true, false)).toEqual({ tipo: 'ok', estado: BASE });
    expect(interpretar(200, { hola: 1 }, true, false)).toMatchObject({ tipo: 'error', codigo: 'respuesta_rara' });
  });
  it('sin API: la muestra solo en local; fuera, un error', () => {
    expect(interpretar(404, null, true, true)).toEqual({ tipo: 'sin_api' });
    expect(interpretar(200, null, false, true)).toEqual({ tipo: 'sin_api' });
    expect(interpretar(404, null, true, false)).toMatchObject({ tipo: 'error', codigo: 'sin_api' });
  });
  it('401 → renovar la sesión', () => {
    expect(interpretar(401, { detail: { codigo: 'sin_sesion', texto: 'x' } }, true, false)).toBe('sin_sesion');
  });
  it('los errores traen su texto, envueltos o sueltos, y el estado si viene', () => {
    expect(interpretar(422, { detail: { codigo: 'voto_invalido', texto: 'Ese nombre no.' } }, true, false)).toEqual({ tipo: 'error', codigo: 'voto_invalido', texto: 'Ese nombre no.' });
    expect(interpretar(503, { codigo: 'no_disponible', texto: 'Ahorita no.' }, true, false)).toEqual({ tipo: 'error', codigo: 'no_disponible', texto: 'Ahorita no.' });
    const ya = { ...BASE, visto: true, voto: { opcion: 'lama', nombre: 'Lama' }, insignia: true };
    expect(interpretar(409, { detail: { codigo: 'ya_votaste', texto: 'Ya votaste.', actual: ya } }, true, false)).toMatchObject({ tipo: 'error', codigo: 'ya_votaste', estado: ya });
    expect(interpretar(409, { detail: { codigo: 'ya_votaste', texto: 'Ya votaste.', ...ya } }, true, false)).toMatchObject({ estado: ya });
  });
});

describe('votoMuestra', () => {
  it('sigue las reglas del contrato', () => {
    const ok = votoMuestra(BASE, { opcion: 'otro', nombre: ' Pelusa ' });
    expect(ok).toEqual({ tipo: 'ok', estado: { ...BASE, visto: true, voto: { opcion: 'otro', nombre: 'Pelusa' }, insignia: true } });
    expect(votoMuestra({ ...BASE, abierta: false }, { opcion: 'lama', nombre: 'Lama' })).toMatchObject({ codigo: 'votacion_cerrada' });
    expect(votoMuestra({ ...BASE, voto: { opcion: 'lama', nombre: 'Lama' } }, { opcion: 'lami', nombre: 'Lami' })).toMatchObject({ codigo: 'ya_votaste' });
    expect(votoMuestra(BASE, { opcion: 'otro', nombre: '' })).toMatchObject({ codigo: 'voto_invalido' });
  });
});
