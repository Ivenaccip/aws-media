import { describe, expect, it } from 'vitest';

import { RESPUESTA_MUESTRA } from '../data/muestraPregunta';
import {
  agruparRuta, EJEMPLOS, escrita, faltaTexto, guardaDe, hayMas, interpretar, largo, ligaSegura, limpio, minuto, NO_CONTESTA, SIN_SESION,
  sinMuestraFuera, textoCuenta, textoEspera, tramo, vista,
  type Parada, type Respuesta,
} from './pregunta';

const parada = (id: string, curso: string, orden: number, familia: string | null = 'F'): Parada => ({
  leccion_id: id, familia, curso, orden, titulo: `T ${id}`, url: `https://www.skool.com/x?md=${id}`, tramos: [],
});

const vacia: Respuesta = { cobertura: 'ninguna', mejor: null, otras: [], ruta: [], antes: null, tope: 20, usos: 0, quedan: 20 };

describe('interpretar', () => {
  it('200 es la respuesta', () => {
    expect(interpretar(200, { cobertura: 'alta' })).toEqual({ tipo: 'ok', datos: { cobertura: 'alta' } });
  });

  it('una respuesta que no es JSON es un servidor estático: no hay API', () => {
    expect(interpretar(200, null, false)).toEqual({ tipo: 'sin_api' });
    expect(interpretar(404, null, false)).toEqual({ tipo: 'sin_api' });
  });

  it('404 sin código es que no hay API; con código es un error del API', () => {
    expect(interpretar(404, { detail: 'Not Found' })).toEqual({ tipo: 'sin_api' });
    expect(interpretar(404, { detail: { codigo: 'no_existe', texto: 'x' } })).toMatchObject({ tipo: 'error', codigo: 'no_existe' });
  });

  it('401 pide entrar con su cuenta, con el texto del servidor si lo trae', () => {
    expect(interpretar(401, { detail: 'Tu sesión venció — vuelve a iniciar sesión' })).toEqual({ tipo: 'sin_sesion', texto: 'Tu sesión venció — vuelve a iniciar sesión' });
    expect(interpretar(401, null)).toEqual({ tipo: 'sin_sesion', texto: SIN_SESION });
  });

  it('el tope del día trae la cuenta para la pantalla', () => {
    const r = interpretar(429, { detail: { codigo: 'tope_diario', texto: 'Ya hiciste tus 20 preguntas de hoy.', tope: 20, usos: 20, quedan: 0, renueva_en_s: 3600 } });
    expect(r).toEqual({
      tipo: 'error', codigo: 'tope_diario', texto: 'Ya hiciste tus 20 preguntas de hoy.', cuenta: { tope: 20, usos: 20, quedan: 0 },
      extra: { renueva_en_s: 3600 }, // lo demás del `detail` viaja aparte
    });
  });

  it('rechazado y no_disponible llegan con su texto, sin cuenta', () => {
    expect(interpretar(422, { detail: { codigo: 'rechazado', texto: 'Ajusta tu pregunta.', motivo: 'Ajusta tu pregunta.' } }))
      .toEqual({ tipo: 'error', codigo: 'rechazado', texto: 'Ajusta tu pregunta.', extra: { motivo: 'Ajusta tu pregunta.' } });
    expect(interpretar(503, { detail: { codigo: 'no_disponible', texto: 'No disponible.' } }))
      .toEqual({ tipo: 'error', codigo: 'no_disponible', texto: 'No disponible.' });
  });

  it('un error sin texto no se queda mudo', () => {
    expect(interpretar(500, null)).toEqual({ tipo: 'error', codigo: 'http_500', texto: 'Algo salió mal (HTTP 500). Inténtalo en unos minutos.' });
  });
});

describe('el texto', () => {
  it('cuenta como el servidor: espacios seguidos valen uno y las orillas no cuentan', () => {
    expect(limpio('  ¿cómo   le doy\n contexto? ')).toBe('¿cómo le doy contexto?');
    expect(largo('  ab   c ')).toBe(4);
  });

  it('un emoji vale un carácter, como en Python', () => {
    expect(largo('🦙🦙')).toBe(2);
  });

  it('pide entre 10 y 500 caracteres', () => {
    expect(faltaTexto('   ')).toBe('Escribe tu pregunta.');
    expect(faltaTexto('¿qué es?')).toMatch(/mínimo 10/);
    expect(faltaTexto('¿qué es un prompt?')).toBeNull();
    expect(faltaTexto('a'.repeat(500))).toBeNull();
    expect(faltaTexto('a'.repeat(501))).toMatch(/500/);
  });
});

describe('minutos', () => {
  it('escribe el minuto como se lee en el video', () => {
    expect(minuto(0)).toBe('0:00');
    expect(minuto(95.7)).toBe('1:35');
    expect(minuto(760)).toBe('12:40');
    expect(minuto(3725)).toBe('1:02:05');
  });

  it('sin minuto (texto escrito de la lección) no inventa uno', () => {
    expect(minuto(null)).toBeNull();
    expect(minuto(undefined)).toBeNull();
    expect(minuto(-1)).toBeNull();
    expect(minuto(Number.NaN)).toBeNull();
  });

  it('un tramo va de un minuto a otro, o es uno solo', () => {
    expect(tramo({ inicio_s: 760, fin_s: 1090 })).toBe('12:40–18:10');
    expect(tramo({ inicio_s: 40, fin_s: 40 })).toBe('0:40');
    expect(tramo({ inicio_s: 40, fin_s: null })).toBe('0:40');
    expect(tramo({ inicio_s: null, fin_s: null })).toBeNull();
  });
});

describe('ligaSegura', () => {
  it('deja pasar las ligas de Skool y de Loom', () => {
    expect(ligaSegura('https://www.skool.com/irremplazables/classroom/00fb9fa3?md=abc')).toBe('https://www.skool.com/irremplazables/classroom/00fb9fa3?md=abc');
    expect(ligaSegura('https://www.loom.com/share/abc')).toBe('https://www.loom.com/share/abc');
  });

  it('la liga de relleno no es un enlace', () => {
    expect(ligaSegura('https://www.skool.com/POR-LLENAR-claude-101-01')).toBeNull();
  });

  it('nada que no sea http(s) se vuelve enlace', () => {
    expect(ligaSegura('javascript:alert(1)')).toBeNull();
    expect(ligaSegura('data:text/html,hola')).toBeNull();
    expect(ligaSegura('/relativa')).toBeNull();
    expect(ligaSegura('')).toBeNull();
    expect(ligaSegura(null)).toBeNull();
  });
});

describe('la ruta', () => {
  it('se agrupa por curso sin cambiar el orden del Aula', () => {
    const g = agruparRuta([parada('p3', 'Prompting', 3, 'Fund'), parada('p4', 'Prompting', 4, 'Fund'), parada('c1', 'Claude 101', 5, 'Claude'), parada('p9', 'Prompting', 9, 'Fund')]);
    expect(g.map((x) => [x.curso, x.familia, x.paradas.map((p) => p.leccion_id)])).toEqual([
      ['Prompting', 'Fund', ['p3', 'p4']],
      ['Claude 101', 'Claude', ['c1']],
      ['Prompting', 'Fund', ['p9']],
    ]);
  });

  it('bajo la respuesta va la ruta si trae algo más que la mejor; si no, «otras»', () => {
    expect(hayMas(RESPUESTA_MUESTRA)).toBe('ruta');
    const sola = { ...RESPUESTA_MUESTRA, ruta: [parada('prompting-04', 'Prompting', 4)] };
    expect(hayMas(sola)).toBe('otras');
    expect(hayMas({ ...sola, otras: [] })).toBeNull();
    expect(hayMas(vacia)).toBeNull();
  });
});

describe('la cuenta del día', () => {
  it('dice cuántas quedan', () => {
    expect(textoCuenta({ tope: 20, usos: 2, quedan: 18 })).toBe('Te quedan 18 de 20 preguntas hoy.');
    expect(textoCuenta({ tope: 20, usos: 19, quedan: 1 })).toBe('Te queda 1 pregunta de 20 hoy.');
    expect(textoCuenta({ tope: 20, usos: 20, quedan: 0 })).toMatch(/Ya usaste tus 20 preguntas de hoy/);
  });
});

describe('la muestra', () => {
  it('usa lecciones y ligas reales, y la mejor está en la ruta', () => {
    expect(RESPUESTA_MUESTRA.cobertura).toBe('alta');
    expect(RESPUESTA_MUESTRA.ruta.some((p) => p.leccion_id === RESPUESTA_MUESTRA.mejor?.leccion_id)).toBe(true);
    for (const p of RESPUESTA_MUESTRA.ruta) expect(ligaSegura(p.url)).not.toBeNull();
  });
});

describe('sinMuestraFuera (la muestra solo en local)', () => {
  it('en local, sin API se queda como la muestra', () => {
    expect(sinMuestraFuera({ tipo: 'sin_api' }, true)).toEqual({ tipo: 'sin_api' });
  });
  it('fuera de local, sin API es un error con texto para la pantalla', () => {
    expect(sinMuestraFuera({ tipo: 'sin_api' }, false)).toEqual({ tipo: 'error', codigo: 'sin_api', texto: NO_CONTESTA });
  });
  it('lo demás pasa igual', () => {
    const r = { tipo: 'ok' as const, datos: 1 };
    expect(sinMuestraFuera(r, false)).toBe(r);
  });
});


describe('escrita (la respuesta escrita del back nuevo)', () => {
  const f = (n: unknown, extra: Record<string, unknown> = {}) => ({ n, leccion_id: `l${String(n)}`, curso: 'Prompting', titulo: `Clase ${String(n)}`, url: 'https://www.skool.com/x', inicio_s: 95, fragmento: ' dice esto ', ...extra });
  it('el back de antes (sin respuesta ni fuentes) da null: la pantalla sigue como siempre', () => {
    expect(escrita({})).toBeNull();
    const vieja: Respuesta = { ...RESPUESTA_MUESTRA };
    delete vieja.respuesta;
    delete vieja.fuentes;
    expect(escrita(vieja)).toBeNull();
  });
  it('lee párrafos con sus citas y las fuentes en orden', () => {
    const e = escrita({
      respuesta: { parrafos: [{ texto: ' Uno. ', citas: [2, 1, 2] }, { texto: 'Dos.', citas: [9] }] },
      fuentes: [f(2), f(1)],
    });
    expect(e?.fuentes.map((x) => x.n)).toEqual([1, 2]);
    expect(e?.fuentes[0]?.fragmento).toBe('dice esto');
    // las citas: sin repetir, en orden y solo las que existen
    expect(e?.parrafos).toEqual([{ texto: 'Uno.', citas: [1, 2] }, { texto: 'Dos.', citas: [] }]);
  });
  it('descarta lo que viene mal y no inventa', () => {
    const e = escrita({
      respuesta: { parrafos: [{ texto: '' }, 'hola', { texto: 'Bien', citas: 'x' }] },
      fuentes: [f(0), f(1.5), f('1'), f(1), f(1, { titulo: 'repetida' }), f(3, { titulo: '  ' }), f(4, { inicio_s: -2, url: 7 }), null],
    });
    expect(e?.fuentes.map((x) => [x.n, x.titulo, x.inicio_s, x.url])).toEqual([[1, 'Clase 1', 95, 'https://www.skool.com/x'], [4, 'Clase 4', null, '']]);
    expect(e?.parrafos).toEqual([{ texto: 'Bien', citas: [] }]);
  });
  it('con respuesta null (cobertura «ninguna») quedan 0 párrafos', () => {
    expect(escrita({ respuesta: null, fuentes: [] })).toEqual({ parrafos: [], fuentes: [] });
  });
  it('el texto se queda como texto (la pantalla no lo pinta como HTML)', () => {
    expect(escrita({ respuesta: { parrafos: [{ texto: '<img src=x onerror=alert(1)>', citas: [] }] }, fuentes: [] })?.parrafos[0]?.texto).toBe('<img src=x onerror=alert(1)>');
  });
  it('la muestra local trae la respuesta escrita con citas que existen y un párrafo general', () => {
    const e = escrita(RESPUESTA_MUESTRA);
    expect(e?.parrafos.length).toBe(3);
    expect(e?.parrafos.map((p) => p.citas)).toEqual([[1], [1, 2], []]);
  });
});

describe('la espera y los ejemplos', () => {
  it('dice en qué va mientras espera', () => {
    expect(textoEspera(0)).toBe('Buscando en las clases…');
    expect(textoEspera(5)).toBe('Leyendo lo que dicen las clases…');
    expect(textoEspera(20)).toMatch(/Escribiendo tu respuesta/);
  });
  it('los 3 ejemplos del dueño se pueden mandar', () => {
    expect(EJEMPLOS).toHaveLength(3);
    for (const q of EJEMPLOS) expect(faltaTexto(q)).toBeNull();
  });
});

describe('vista (qué enseñar con cada respuesta)', () => {
  const base: Respuesta = { ...RESPUESTA_MUESTRA };
  const conTexto = { parrafos: [{ texto: 'Hola.', citas: [] }] };
  it('fuera de tema: solo la línea amable', () => {
    expect(vista({ ...base, fuera_de_tema: true })).toBe('fuera_de_tema');
    expect(vista({ ...base, fuera_de_tema: false })).toBe('escrita');
  });
  it('contesta siempre: alta, parcial y ninguna con párrafos son respuesta escrita', () => {
    for (const cobertura of ['alta', 'parcial', 'ninguna'] as const) {
      expect(vista({ ...base, cobertura, mejor: null, respuesta: conTexto, fuentes: [] })).toBe('escrita');
    }
  });
  it('el back de antes (sin respuesta ni fuentes) sigue con la clase y su minuto', () => {
    const vieja: Respuesta = { ...base };
    delete vieja.respuesta;
    delete vieja.fuentes;
    expect(vista(vieja)).toBe('clase');
    expect(vista({ ...vieja, cobertura: 'ninguna', mejor: null })).toBe('clase');
  });
  it('sin párrafos: la clase si la encontró; si no, la respuesta escrita dice que no pudo', () => {
    expect(vista({ ...base, respuesta: null })).toBe('clase');
    expect(vista({ ...base, respuesta: null, mejor: null })).toBe('escrita');
    // «ninguna» con respuesta null (Ivenaccip/aws-media#262): la tarjeta de siempre, no «te contesto»
    expect(vista({ ...base, cobertura: 'ninguna', mejor: null, respuesta: null, fuentes: [] })).toBe('clase');
  });
});

describe('guarda', () => {
  it('solo cuenta si el back manda un booleano', () => {
    expect(guardaDe({ guarda: true })).toBe(true);
    expect(guardaDe({ guarda: false })).toBe(false);
    expect(guardaDe({})).toBeUndefined();
    expect(guardaDe({ guarda: 'sí' })).toBeUndefined();
  });
});
