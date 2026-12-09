import { afterEach, describe, expect, it, vi } from 'vitest';

import { muestraClases } from '../../data/muestraAdmin';
import { SIN_API } from './api';
import {
  aceptar,
  archivarClase,
  cargarClases,
  codigoDe,
  confirmarSubida,
  crearClase,
  cuerpoCambios,
  cuerpoNuevo,
  duracionLarga,
  editarClase,
  ErrorApi,
  esFalloAmbiguo,
  esRechazoDefinitivo,
  esSinApi,
  esSubidaCambio,
  estaArchivada,
  etiquetaEstado,
  fechaLarga,
  largo,
  ligaSegura,
  lineaDelVideo,
  motivoDeRechazo,
  numeroSiguiente,
  ordenar,
  pedirApi,
  SIN_CONEXION,
  tamano,
  textoDeFalla,
  tieneVideo,
  tonoEstado,
  validar,
  CAMPOS_VACIOS,
  type Clase,
  type LimitesClases,
} from './clases';

const L: LimitesClases = muestraClases(false).limites;

function clase(extra: Partial<Clase> = {}): Clase {
  return {
    id: 'cl-12345678', numero: 3, titulo: 'Contexto', resumen: null, grabada_en: null, origen: 'archivo', nombre_original: null,
    liga: null, bytes: null, duracion_s: null, estado: 'borrador', paso: null, error: null, publicada: false,
    creado: '2026-12-01 18:00:00.000000', actualizado: '2026-12-01 18:00:00.000000', archivada_en: null, ...extra,
  };
}

/** Una respuesta como la de fetch, con el content-type que se le diga. */
function respuesta(estado: number, cuerpo: unknown, tipo = 'application/json'): Response {
  const texto = typeof cuerpo === 'string' ? cuerpo : JSON.stringify(cuerpo);
  return new Response(estado === 204 ? null : texto, { status: estado, headers: { 'content-type': tipo } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('pedirApi', () => {
  it('pide al mismo dominio con la cookie, y manda el cuerpo como JSON', async () => {
    const f = vi.fn(async () => respuesta(201, { clase: clase() }));
    vi.stubGlobal('fetch', f);
    await crearClase({ clave: 'k', numero: 3, titulo: 'Contexto', origen: 'archivo' });
    const [ruta, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(ruta).toBe('/api/admin/clases');
    expect(init.method).toBe('POST');
    expect(init.credentials).toBe('same-origin');
    expect(JSON.parse(String(init.body))).toEqual({ clave: 'k', numero: 3, titulo: 'Contexto', origen: 'archivo' });
  });

  it('las rutas de una clase llevan el id escapado y el método que toca', async () => {
    const f = vi.fn(async () => respuesta(200, { clase: clase(), ok: true }));
    vi.stubGlobal('fetch', f);
    await editarClase('cl-1/../x', { titulo: 'Otro' });
    await archivarClase('cl-12345678');
    await confirmarSubida('cl-12345678', 'video.mp4', 'tok');
    await cargarClases(true);
    const llamadas = f.mock.calls as unknown as [string, RequestInit][];
    expect(llamadas[0]![0]).toBe('/api/admin/clases/cl-1%2F..%2Fx');
    expect(llamadas[0]![1].method).toBe('PATCH');
    expect(llamadas[1]![1].method).toBe('DELETE');
    expect(JSON.parse(String(llamadas[2]![1].body))).toEqual({ nombre: 'video.mp4', token: 'tok' });
    expect(llamadas[3]![0]).toBe('/api/admin/clases?archivadas=1');
  });

  it('un error del servidor llega con su texto y su código', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => respuesta(409, { detail: { codigo: 'numero_repetido', texto: 'Ya hay una clase 3.' } })));
    const e = await pedirApi('/api/admin/clases').catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ErrorApi);
    expect((e as ErrorApi).message).toBe('Ya hay una clase 3.');
    expect((e as ErrorApi).estado).toBe(409);
    expect(codigoDe(e)).toBe('numero_repetido');
    expect(esSinApi(e)).toBe(false);
  });

  it('sin red es el estado 0, y cuenta como «sin API» y como fallo ambiguo', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))));
    const e = await pedirApi('/api/admin/clases').catch((x: unknown) => x);
    expect((e as ErrorApi).estado).toBe(0);
    expect((e as ErrorApi).message).toBe(SIN_CONEXION);
    expect(esSinApi(e)).toBe(true);
    expect(esFalloAmbiguo(e)).toBe(true);
  });

  it('una página HTML (el OS solo con Vite) no es el API: aunque diga 200, es «sin API»', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => respuesta(200, '<!doctype html>', 'text/html')));
    const e = await pedirApi('/api/admin/clases').catch((x: unknown) => x);
    expect(esSinApi(e)).toBe(true);
    expect((e as ErrorApi).message).toBe(SIN_API);
  });

  it('un cancelar (AbortError) no se disfraza de falla de red', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new DOMException('corte', 'AbortError'))));
    const e = await pedirApi('/api/admin/clases').catch((x: unknown) => x);
    expect(e).toBeInstanceOf(DOMException);
  });

  it('solo pide rutas /api/ del propio sitio', async () => {
    await expect(pedirApi('https://otro.com/api/x')).rejects.toThrow();
  });
});

describe('textoDeFalla', () => {
  it('usa el texto del servidor cuando lo trae', () => {
    expect(textoDeFalla(503, { codigo: 'no_nube', texto: 'El panel no está en la nube.' }, true)).toBe('El panel no está en la nube.');
    expect(textoDeFalla(403, 'Solo para administradores', true)).toBe('Solo para administradores');
  });

  it('sin texto, dice lo que la persona puede hacer y nunca enseña la lista técnica del 422', () => {
    expect(textoDeFalla(401, null, true)).toMatch(/Vuelve a entrar/);
    expect(textoDeFalla(422, [{ loc: ['body'] }], true)).toBe('Revisa lo que escribiste: hay un dato que no es válido.');
    expect(textoDeFalla(500, null, true)).toMatch(/HTTP 500/);
  });
});

describe('qué se puede hacer con una falla', () => {
  const con = (codigo: string, estado = 409) => new ErrorApi(estado, 'x', { codigo, texto: 'x' });
  it('los rechazos definitivos de confirmar sueltan la subida; los demás se reintentan', () => {
    expect(esRechazoDefinitivo(con('archivo_no_esta', 422))).toBe(true);
    expect(esRechazoDefinitivo(con('tipo_no_soportado', 422))).toBe(true);
    expect(esRechazoDefinitivo(con('s3_fallo', 502))).toBe(false);
    expect(esRechazoDefinitivo(new Error('red'))).toBe(false);
  });
  it('subida_cambio es una subida que ya no es la vigente', () => {
    expect(esSubidaCambio(con('subida_cambio'))).toBe(true);
    expect(esSubidaCambio(con('estado_no_permite'))).toBe(false);
  });
  it('un 5xx es ambiguo; un 4xx no', () => {
    expect(esFalloAmbiguo(new ErrorApi(503, 'x', null))).toBe(true);
    expect(esFalloAmbiguo(new ErrorApi(409, 'x', null))).toBe(false);
  });
});

describe('lo que se enseña', () => {
  it('el chip dice el estado; uno desconocido se pinta tal cual; la archivada es «Archivada»', () => {
    expect(etiquetaEstado(clase({ estado: 'subido' }))).toBe('Subido');
    expect(etiquetaEstado(clase({ estado: 'esperando_aprobacion' }))).toBe('esperando_aprobacion');
    expect(etiquetaEstado(clase({ estado: 'subido', archivada_en: '2026-12-01 18:00:00.000000' }))).toBe('Archivada');
    expect(estaArchivada(clase())).toBe(false);
  });

  it('el tono del chip sigue al estado', () => {
    expect(tonoEstado('subiendo')).toBe('subiendo');
    expect(tonoEstado('procesando')).toBe('subiendo');
    expect(tonoEstado('subido')).toBe('listo');
    expect(tonoEstado('error')).toBe('falla');
    expect(tonoEstado('borrador')).toBe('neutro');
  });

  it('solo una clase con archivo y bytes, ya subida, tiene video que ver', () => {
    expect(tieneVideo(clase({ estado: 'subido', bytes: 10 }))).toBe(true);
    expect(tieneVideo(clase({ estado: 'subiendo', bytes: 10 }))).toBe(false);
    expect(tieneVideo(clase({ estado: 'subido', bytes: 0 }))).toBe(false);
    expect(tieneVideo(clase({ origen: 'liga', estado: 'subido', bytes: 10 }))).toBe(false);
  });

  it('la línea del video dice duración y peso, o que falta medir', () => {
    expect(lineaDelVideo(clase({ estado: 'subido', bytes: 1_400_000_000, duracion_s: 3725 }))).toBe('Listo: 1 h 02 min · 1.4 GB');
    expect(lineaDelVideo(clase({ estado: 'subido', bytes: 824_000_000 }))).toBe('Subido: 824.0 MB. Falta medir cuánto dura.');
    expect(lineaDelVideo(clase())).toBe('');
  });

  it('duraciones y tamaños', () => {
    expect(duracionLarga(50)).toBe('50 s');
    expect(duracionLarga(45 * 60)).toBe('45 min');
    expect(duracionLarga(3725)).toBe('1 h 02 min');
    expect(tamano(824_000_000)).toBe('824.0 MB');
    expect(tamano(1_400_000_000)).toBe('1.4 GB');
  });

  it('la fecha sin hora no baja un día', () => {
    expect(fechaLarga('2026-03-12')).toBe('12 de marzo de 2026');
    expect(fechaLarga(null)).toBeNull();
    expect(fechaLarga('ayer')).toBeNull();
  });

  it('solo una liga https se vuelve enlace', () => {
    expect(ligaSegura('https://ejemplo.com/x')).toBe('https://ejemplo.com/x');
    expect(ligaSegura('javascript:alert(1)')).toBeNull();
    expect(ligaSegura('http://ejemplo.com')).toBeNull();
    expect(ligaSegura('no es liga')).toBeNull();
  });

  it('ordena por número y, en empate, por cuándo se creó', () => {
    const a = clase({ id: 'a', numero: 2 });
    const b = clase({ id: 'b', numero: 1, creado: '2026-12-02 00:00:00.000000' });
    const c = clase({ id: 'c', numero: 1, creado: '2026-12-01 00:00:00.000000' });
    expect(ordenar([a, b, c]).map((x) => x.id)).toEqual(['c', 'b', 'a']);
  });

  it('un emoji cuenta como un carácter, como en el servidor', () => {
    expect(largo('🎬 Clase')).toBe(7);
  });
});

describe('el formulario', () => {
  it('pide número entero dentro de los límites del servidor y título', () => {
    expect(validar({ ...CAMPOS_VACIOS }, L)).toEqual({
      numero: 'Escribe el número de la clase: un número entero, como 5.',
      titulo: 'Escribe el título de la clase.',
    });
    expect(validar({ ...CAMPOS_VACIOS, numero: '1000', titulo: 'x' }, L).numero).toBe('El número de la clase va de 1 a 999.');
    expect(validar({ ...CAMPOS_VACIOS, numero: '3', titulo: 'x' }, L)).toEqual({});
    expect(validar({ ...CAMPOS_VACIOS, numero: '3', titulo: 'x' }, L, true).liga).toBe('Pega la liga de la clase.');
  });

  it('el número sugerido es el que sigue al mayor', () => {
    expect(numeroSiguiente([], L)).toBe('1');
    expect(numeroSiguiente([clase({ numero: 2 }), clase({ numero: 7 })], L)).toBe('8');
    expect(numeroSiguiente([clase({ numero: 999 })], L)).toBe('');
  });

  it('una clase nueva con liga es de liga; sin ella, de archivo; lo vacío no viaja', () => {
    expect(cuerpoNuevo({ numero: ' 4 ', titulo: ' Atajos ', grabada_en: '', resumen: ' ', liga: 'https://e.com' }, 'k')).toEqual({
      clave: 'k', numero: 4, titulo: 'Atajos', origen: 'liga', liga: 'https://e.com',
    });
    expect(cuerpoNuevo({ numero: '5', titulo: 'Video', grabada_en: '2026-12-01', resumen: 'Para qué', liga: '' }, 'k')).toEqual({
      clave: 'k', numero: 5, titulo: 'Video', origen: 'archivo', grabada_en: '2026-12-01', resumen: 'Para qué',
    });
  });

  it('al editar solo viaja lo que cambió; vaciar el resumen o la fecha manda null', () => {
    const antes = clase({ resumen: 'Viejo', grabada_en: '2026-11-01' });
    expect(cuerpoCambios(antes, { numero: '3', titulo: 'Contexto', grabada_en: '2026-11-01', resumen: 'Viejo', liga: '' })).toEqual({});
    expect(cuerpoCambios(antes, { numero: '4', titulo: 'Nuevo', grabada_en: '', resumen: '', liga: 'https://x.com' })).toEqual({
      numero: 4, titulo: 'Nuevo', resumen: null, grabada_en: null,
    });
    const deLiga = clase({ origen: 'liga', liga: 'https://a.com' });
    expect(cuerpoCambios(deLiga, { numero: '3', titulo: 'Contexto', grabada_en: '', resumen: '', liga: 'https://b.com' })).toEqual({ liga: 'https://b.com' });
  });
});

describe('el archivo, contra los límites del servidor', () => {
  it('el selector acepta lo que dice el servidor', () => {
    expect(aceptar(L)).toBe('.mp4,.mov,.m4v,video/mp4,video/quicktime,video/x-m4v');
  });

  it('rechaza otra extensión, un archivo vacío o uno que pesa de más', () => {
    expect(motivoDeRechazo({ name: 'clase.avi', size: 10 }, L)).toMatch(/\.mp4, \.mov, \.m4v/);
    expect(motivoDeRechazo({ name: 'clase.MP4', size: 0 }, L)).toBe('Ese archivo está vacío. Elige otro video.');
    expect(motivoDeRechazo({ name: 'clase.mov', size: 6e9 }, L)).toMatch(/lo máximo es 5\.4 GB/);
    expect(motivoDeRechazo({ name: 'clase.MOV', size: 10 }, L)).toBeNull();
  });
});

describe('la muestra', () => {
  it('trae vivas y archivadas por separado, sin correos ni ligas reales', () => {
    const vivas = muestraClases(false).clases;
    const viejas = muestraClases(true).clases;
    expect(vivas.length).toBeGreaterThan(0);
    expect(vivas.every((c) => !estaArchivada(c))).toBe(true);
    expect(viejas.every(estaArchivada)).toBe(true);
    for (const c of [...vivas, ...viejas]) if (c.liga) expect(new URL(c.liga).hostname).toBe('ejemplo.com');
  });
});
