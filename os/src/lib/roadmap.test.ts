import { describe, expect, it } from 'vitest';

import { aPasos, CLASE_SIN_DATOS, eligeCamino, etapasArmado, interpretar, minutosDe, NO_RESPONDE, PASOS_MUESTRA, pasosDeSemana, semanaTxt } from './roadmap';

const SKOOL = 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=9348c7f91f624938b8a3ff00c8a7b303';

/** Un roadmap con la forma del contrato: 16 pasos, 4 por semana, la entrega al final de la semana. */
function cuerpo(cambia: (pasos: Record<string, unknown>[]) => void = () => {}, camino = 'desde-cero') {
  const pasos: Record<string, unknown>[] = Array.from({ length: 16 }, (_, j) => ({
    s: Math.floor(j / 4) + 1,
    t: `Paso ${j + 1}`,
    m: 25,
    clase: { leccion_id: `flash-0${(j % 8) + 1}`, titulo: 'IA generativa', curso: 'Flash Básico', url: SKOOL, inicio_s: null },
  }));
  pasos[5] = { ...pasos[5], h: 'COI', premio: true, obra: { tipo: 'COI', t: 'Tu primer COI' } };
  pasos[7] = { s: 2, t: 'Guarda tres prompts', m: 30, ent: true, h: 'Biblioteca de prompts', obra: { tipo: 'Entrega', t: 'Tres prompts' }, clase: null };
  cambia(pasos);
  return { camino, version: 1, pasos };
}

describe('aPasos (lo que mandó el API, revisado)', () => {
  it('un roadmap con la forma del contrato pasa entero', () => {
    const p = aPasos(cuerpo(), 'desde-cero')!;
    expect(p).toHaveLength(16);
    expect(p[0]).toEqual({ s: 1, t: 'Paso 1', m: 25, clase: 'Flash Básico · IA generativa', liga: SKOOL });
    expect(p[5]).toMatchObject({ h: 'COI', premio: true, obra: { tipo: 'COI', t: 'Tu primer COI' } });
    expect(p[7]).toEqual({ s: 2, t: 'Guarda tres prompts', m: 30, ent: true, h: 'Biblioteca de prompts', obra: { tipo: 'Entrega', t: 'Tres prompts' } });
  });

  it('sin liga que se pueda abrir no hay «Ver clase» (null, de relleno o que no es http)', () => {
    const p = aPasos(
      cuerpo((ps) => {
        ps[0] = { ...ps[0], clase: { titulo: 'Introducción', curso: 'Claude 101', url: null } };
        ps[1] = { ...ps[1], clase: { titulo: 'X', curso: 'Y', url: 'https://www.skool.com/POR-LLENAR' } };
        ps[2] = { ...ps[2], clase: { titulo: 'X', curso: 'Y', url: 'javascript:alert(1)' } };
      }),
      'desde-cero',
    )!;
    expect(p[0]).toEqual({ s: 1, t: 'Paso 1', m: 25, clase: 'Claude 101 · Introducción' });
    expect(p[1]!.liga).toBeUndefined();
    expect(p[2]!.liga).toBeUndefined();
  });

  it('un paso de clase que la tabla todavía no tiene (leccion sin clase) no se ve como tarea', () => {
    const p = aPasos(cuerpo((ps) => void (ps[2] = { s: 1, t: 'Paso 3', m: 35, leccion: 'edicion-ia-07', clase: null })), 'desde-cero')!;
    expect(p[2]).toEqual({ s: 1, t: 'Paso 3', m: 35, clase: CLASE_SIN_DATOS });
  });

  it('una tarea sin clase no trae clase ni liga', () => {
    const p = aPasos(cuerpo((ps) => void (ps[4] = { s: 2, t: 'Guarda tus prompts', m: 20, h: 'Biblioteca de prompts', clase: null })), 'desde-cero')!;
    expect(p[4]).toEqual({ s: 2, t: 'Guarda tus prompts', m: 20, h: 'Biblioteca de prompts' });
  });

  it('una herramienta o un tipo de obra que el OS no tiene se quitan, no rompen la pantalla', () => {
    const p = aPasos(
      cuerpo((ps) => {
        ps[0] = { ...ps[0], h: 'Constructor de bots', obra: { tipo: 'Video', t: 'Tu video' } };
      }),
      'desde-cero',
    )!;
    expect(p[0]!.h).toBeUndefined();
    expect(p[0]!.obra).toBeUndefined();
  });

  it('sin la forma del contrato: null', () => {
    expect(aPasos(null, 'desde-cero')).toBeNull();
    expect(aPasos(cuerpo(), 'mi-negocio')).toBeNull(); // otro camino
    expect(aPasos(cuerpo((ps) => void ps.pop()), 'desde-cero')).toBeNull(); // 15 pasos
    expect(aPasos(cuerpo((ps) => void (ps[3] = { ...ps[3], s: 2 })), 'desde-cero')).toBeNull(); // 3 en la semana 1
    expect(aPasos(cuerpo((ps) => void (ps[9] = { ...ps[9], t: '  ' })), 'desde-cero')).toBeNull();
    expect(aPasos(cuerpo((ps) => void (ps[9] = { ...ps[9], m: 0 })), 'desde-cero')).toBeNull();
    expect(aPasos(cuerpo((ps) => void ((ps as unknown[])[9] = 'paso')), 'desde-cero')).toBeNull();
  });
});

describe('interpretar (respuestas de /api/os/roadmap/{camino})', () => {
  it('200 con la forma del contrato: los pasos', () => {
    const r = interpretar(200, cuerpo(), true, 'desde-cero');
    expect(r).toMatchObject({ tipo: 'ok' });
  });

  it('401 se ve por el estado, sin mirar el cuerpo', () => {
    expect(interpretar(401, { detail: 'Token inválido' }, true, 'desde-cero')).toBe('sin_sesion');
    expect(interpretar(401, null, false, 'desde-cero')).toBe('sin_sesion');
  });

  it('sin API (HTML o 404 sin código): error, nunca la muestra', () => {
    expect(interpretar(200, null, false, 'desde-cero')).toEqual({ tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE });
    expect(interpretar(404, { detail: 'Not Found' }, true, 'desde-cero')).toEqual({ tipo: 'error', codigo: 'sin_api', texto: NO_RESPONDE });
  });

  it('los errores del servidor traen su {codigo, texto}', () => {
    expect(interpretar(503, { detail: { codigo: 'no_disponible', texto: 'Tu roadmap no está disponible ahorita.' } }, true, 'audiencia')).toEqual({
      tipo: 'error',
      codigo: 'no_disponible',
      texto: 'Tu roadmap no está disponible ahorita.',
    });
    expect(interpretar(500, {}, true, 'audiencia')).toEqual({ tipo: 'error', codigo: 'http_500', texto: NO_RESPONDE });
  });

  it('un 200 que no tiene la forma: roadmap incompleto', () => {
    expect(interpretar(200, { camino: 'desde-cero', pasos: [] }, true, 'desde-cero')).toMatchObject({ tipo: 'error', codigo: 'roadmap_incompleto' });
  });
});

describe('semanas sin fechas', () => {
  it('cada semana dice sus pasos', () => {
    const llano = (t: string) => t.replace(/\u00a0/g, ' ');
    expect([1, 2, 3, 4].map((w) => llano(semanaTxt(w)))).toEqual([
      'Semana 1 · pasos 1 al 4',
      'Semana 2 · pasos 5 al 8',
      'Semana 3 · pasos 9 al 12',
      'Semana 4 · pasos 13 al 16',
    ]);
    expect(llano(pasosDeSemana(3))).toBe('pasos 9 al 12');
    // solo se corta renglón junto a «·»
    expect(semanaTxt(4).split(' ')).toEqual(['Semana\u00a04', '·', 'pasos\u00a013\u00a0al\u00a016']);
  });
});

describe('eligeCamino', () => {
  const antes = { camino: 'mi-negocio', hechos: 6 };
  it('otro camino: los pasos vuelven a 0', () => {
    expect(eligeCamino(antes, 'vender-ia')).toEqual({ camino: 'vender-ia', hechos: 0 });
  });
  it('volver al de antes recupera los suyos', () => {
    expect(eligeCamino(antes, 'mi-negocio')).toEqual({ camino: 'mi-negocio', hechos: 6 });
  });
});

describe('la muestra (solo en local)', () => {
  it('16 pasos, 4 por semana y sin ligas', () => {
    expect(PASOS_MUESTRA).toHaveLength(16);
    expect(PASOS_MUESTRA.map((p) => p.s)).toEqual([1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4]);
    expect(PASOS_MUESTRA.some((p) => p.liga)).toBe(false);
    expect(minutosDe(PASOS_MUESTRA)).toBeGreaterThan(0);
  });
});

describe('etapasArmado (el rompecabezas cuenta con el roadmap real)', () => {
  it('las cuentas salen de los pasos del camino', () => {
    const p = aPasos(cuerpo(), 'desde-cero')!;
    const et = etapasArmado(p, 'Desde cero');
    expect(et).toHaveLength(8);
    const n = Object.fromEntries(et);
    expect(n['Tomé el camino que elegiste']).toBe('Desde cero');
    expect(n['Traje las clases de tu camino']).toBe('15\u00a0clases');
    expect(n['Acomodé tus 4 semanas']).toBe('16\u00a0pasos');
    expect(n['Puse tus entregas']).toBe('1\u00a0entrega');
    expect(n['Marqué tus herramientas']).toBe('2\u00a0herramientas');
    expect(n['Sumé el tiempo de cada paso']).toBe(`unas\u00a0${Math.round(minutosDe(p) / 60)}\u00a0horas`);
  });

  it('sin roadmap todavía no lleva ningún número', () => {
    for (const [, n] of etapasArmado(null, 'Desde cero')) expect(n).not.toMatch(/\d/);
  });

  it('ya no habla de tu actividad en Skool ni de beneficios', () => {
    const t = etapasArmado(PASOS_MUESTRA, 'X').map(([a, b]) => a + ' ' + b).join(' ');
    expect(t).not.toMatch(/Skool|beneficio|publicaciones|comentarios/);
  });
});

