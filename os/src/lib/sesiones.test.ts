import { afterEach, describe, expect, it, vi } from 'vitest';

import { cuando, debeSonar, deApi, enVivo, esDescanso, hora, horaCdmx, horaOtras, leerSesiones, marcaCampana, msAlCambio, olvidarSesiones, siguiente, ZONA_OTRAS } from './sesiones';

// Como lo devuelve /api/os/sesiones (el calendario de Skool del 18 dic 2026, recortado).
const API = {
  actualizado_en: '2026-12-18T20:30:00Z',
  sesiones: [
    { id: 'onboarding', titulo: 'Primeros Pasos (Onboarding)', inicio: '2026-12-22T00:00:00Z', fin: '2026-12-22T01:00:00Z' },
    { id: 'producto', titulo: 'Clase de Producto', inicio: '2026-12-18T20:00:00Z', fin: '2026-12-18T21:00:00Z' },
    { id: 'creando', titulo: 'Creando Contigo (Soporte)', inicio: '2026-12-23T00:00:00Z', fin: '2026-12-23T01:00:00Z' },
    { id: 'raro', titulo: '', inicio: '2026-12-24T00:00:00Z', fin: '2026-12-24T01:00:00Z' },
    { id: 'roto', titulo: 'Sin fecha', inicio: 'pronto', fin: '2026-12-24T01:00:00Z' },
  ],
};

describe('sesiones del calendario de Skool', () => {
  it('lee la respuesta del API, descarta lo que no entiende y ordena', () => {
    const l = deApi(API);
    expect(l.map((s) => s.id)).toEqual(['producto', 'onboarding', 'creando']);
    expect(deApi(null)).toEqual([]);
    expect(deApi({ sesiones: 'no' })).toEqual([]);
  });

  it('pone la hora de CDMX y la de Bogotá y Quito', () => {
    const [prod, onb] = deApi(API);
    expect(horaCdmx(prod!)).toBe('2:00 p. m. CDMX');
    expect(horaOtras(prod!)).toBe('3:00 p. m. Bogotá y Quito');
    expect(horaCdmx(onb!)).toBe('6:00 p. m. CDMX');
    expect(horaOtras(onb!)).toBe('7:00 p. m. Bogotá y Quito');
    expect(hora(new Date('2026-12-18T06:05:00Z'))).toBe('12:05 a. m.');
    expect(hora(new Date('2026-12-18T18:00:00Z'))).toBe('12:00 p. m.');
    expect(hora(new Date('2026-12-18T15:30:00Z'), ZONA_OTRAS)).toBe('10:30 a. m.');
  });

  it('la siguiente es la primera que no ha terminado; la que está en vivo cuenta', () => {
    const l = deApi(API);
    const durante = new Date('2026-12-18T20:30:00Z');
    expect(siguiente(l, durante)?.id).toBe('producto');
    expect(enVivo(l[0]!, durante)).toBe(true);
    const despues = new Date('2026-12-18T21:00:00Z');
    expect(siguiente(l, despues)?.id).toBe('onboarding');
    expect(enVivo(l[1]!, despues)).toBe(false);
    expect(siguiente(l, new Date('2027-01-01T00:00:00Z'))).toBeUndefined();
  });

  it('dice Hoy, Mañana o el día con el calendario de CDMX', () => {
    const [prod, onb, cc] = deApi(API);
    const viernes = new Date('2026-12-18T19:00:00Z'); // 1 p. m. en CDMX
    expect(cuando(prod!, viernes)).toBe('Hoy');
    expect(cuando(onb!, viernes)).toBe('Lun 21 dic'); // 6 p. m. del lunes en CDMX, aunque en UTC ya sea martes
    expect(cuando(cc!, new Date('2026-12-21T20:00:00Z'))).toBe('Mañana');
    // a las 11:30 p. m. del lunes en CDMX ya es martes en UTC: la del martes sigue siendo «Mañana»
    expect(cuando(cc!, new Date('2026-12-22T05:30:00Z'))).toBe('Mañana');
  });
});

describe('la campana', () => {
  const [prod] = deApi(API);
  const p = prod!;

  it('suena al empezar y en los primeros 10 minutos, no antes ni después', () => {
    expect(debeSonar(p, new Date('2026-12-18T19:59:59Z'), null, false)).toBe(false);
    expect(debeSonar(p, new Date('2026-12-18T20:00:00Z'), null, false)).toBe(true);
    expect(debeSonar(p, new Date('2026-12-18T20:09:59Z'), null, false)).toBe(true);
    expect(debeSonar(p, new Date('2026-12-18T20:10:00Z'), null, false)).toBe(false);
    expect(debeSonar(undefined, new Date('2026-12-18T20:00:00Z'), null, false)).toBe(false);
  });

  it('no suena dos veces por la misma sesión ni si está silenciada', () => {
    const t = new Date('2026-12-18T20:01:00Z');
    expect(debeSonar(p, t, marcaCampana(p), false)).toBe(false);
    expect(debeSonar(p, t, null, true)).toBe(false);
    expect(marcaCampana(p)).toBe('producto@2026-12-18T20:00:00.000Z');
    // la misma sesión que se repite otro día sí vuelve a sonar
    expect(debeSonar({ ...p, inicio: new Date('2026-12-25T20:00:00Z'), fin: new Date('2026-12-25T21:00:00Z') }, new Date('2026-12-25T20:00:30Z'), marcaCampana(p), false)).toBe(true);
  });

  it('sabe cuánto falta para que la tarjeta cambie sola', () => {
    const l = deApi(API);
    expect(msAlCambio(l, new Date('2026-12-18T19:59:00Z'))).toBe(60_000);
    expect(msAlCambio(l, new Date('2026-12-18T20:30:00Z'))).toBe(30 * 60_000);
    expect(msAlCambio(l, new Date('2027-01-01T00:00:00Z'))).toBeNull();
  });
});

describe('leerSesiones', () => {
  afterEach(() => {
    olvidarSesiones();
    vi.unstubAllGlobals();
  });

  const respuesta = (estado: number, cuerpo: unknown) =>
    new Response(JSON.stringify(cuerpo), { status: estado, headers: { 'content-type': 'application/json' } });

  it('pide una sola vez por visita', async () => {
    const f = vi.fn(async () => respuesta(200, API));
    vi.stubGlobal('fetch', f);
    const [a, b] = await Promise.all([leerSesiones(), leerSesiones()]);
    expect(a).toHaveLength(3);
    expect(b).toBe(a);
    await leerSesiones();
    expect(f).toHaveBeenCalledTimes(1);
  });

  it('si falla, no hay sesiones y la próxima vez vuelve a intentar', async () => {
    const f = vi.fn(async () => respuesta(503, { detail: { codigo: 'sin_calendario', texto: '…' } }));
    vi.stubGlobal('fetch', f);
    expect(await leerSesiones()).toEqual([]);
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('sin red'); }));
    expect(await leerSesiones()).toEqual([]);
    const ok = vi.fn(async () => respuesta(200, API));
    vi.stubGlobal('fetch', ok);
    expect(await leerSesiones()).toHaveLength(3);
    expect(f).toHaveBeenCalledTimes(1);
  });
});

describe('días de descanso', () => {
  // como llegó de Skool el 21 dic 2026: un evento de todo el día que se repite
  const [d] = deApi({ actualizado_en: '2026-12-21T18:04:20Z', sesiones: [
    { id: 'descanso', titulo: 'Descanso - Equipo FAI', inicio: '2026-12-21T07:00:00Z', fin: '2026-12-22T07:00:00Z' },
  ] });
  const descanso = d!;

  it('se reconocen por el título, con o sin mayúsculas', () => {
    expect(esDescanso(descanso)).toBe(true);
    expect(esDescanso({ ...descanso, titulo: 'Equipo FAI descansa' })).toBe(true);
    expect(esDescanso({ ...descanso, titulo: 'Primeros Pasos (Onboarding)' })).toBe(false);
  });

  it('no suenan aunque estén «en curso»', () => {
    expect(enVivo(descanso, new Date('2026-12-21T07:00:00Z'))).toBe(true);
    expect(debeSonar(descanso, new Date('2026-12-21T07:00:00Z'), null, false)).toBe(false);
  });
});
