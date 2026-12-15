import { afterEach, describe, expect, it, vi } from 'vitest';

import { muestraClases } from '../../data/muestraAdmin';
import { ErrorApi, type Clase, type LimitesClases } from './clases';
import {
  tiempoDePaso,
  lineaDelAula,
  partirPost,
  unirPost,
  faltaEnPost,
  POST_MAX,
  TITULO_POST_MAX,
  avisosDeRetiro,
  textoAlRestaurar,
  textoPostConError,
  agregarCurso,
  agrupar,
  revisarCursoNuevo,
  revisarFamiliaNueva,
  SIN_RUTA_CURSO,
  cambiosEdicion,
  camposEdicion,
  faltaLigaSkool,
  ligaSkool,
  validarEdicion,
  costoDelError,
  cuerpoLeccion,
  dolares,
  enLinea,
  enLista,
  ensayarProceso,
  estadoLeccion,
  estaRetirada,
  etiquetaPaso,
  limitesGrabacion,
  lineaDeMovimiento,
  lugarSiguiente,
  etiquetaPartida,
  montoPartida,
  procesarLeccion,
  quienHizo,
  retirarLeccion,
  sustitutaDelError,
  validarLeccion,
} from './grabaciones';

const L: LimitesClases = {
  max_bytes: 5 * 1024 ** 3,
  max_bytes_grabacion: 4 * 1000 ** 3,
  extensiones: ['.mp4'],
  content_types: ['video/mp4'],
  presign_s: 900,
  duracion_min_s: 60,
  duracion_max_s: 7200,
  titulo_max: 120,
  resumen_max: 140,
  numero_min: 1,
  numero_max: 999,
};

function leccion(extra: Partial<Clase>): Clase {
  return {
    id: 'cl-1', numero: 1, titulo: 'Uno', resumen: null, grabada_en: null, origen: 'archivo', nombre_original: null, liga: null,
    bytes: null, duracion_s: null, estado: 'borrador', paso: null, error: null, publicada: false, creado: '2026-12-09 10:00:00',
    actualizado: '2026-12-09 10:00:00', archivada_en: null, curso: 'Claude 101', ...extra,
  };
}

describe('estadoLeccion', () => {
  it('dice qué espera de la persona en cada estado', () => {
    expect(estadoLeccion(leccion({}))).toEqual({ texto: 'Falta el video', tono: 'atender', atender: true });
    expect(estadoLeccion(leccion({ estado: 'subido', duracion_s: 600 })).texto).toBe('Lista para procesar');
    expect(estadoLeccion(leccion({ estado: 'subido' })).texto).toBe('Falta medir el video');
    expect(estadoLeccion(leccion({ estado: 'procesando', paso: 'subir_loom' })).texto).toBe('Procesando · Subir a Loom');
    expect(estadoLeccion(leccion({ estado: 'error' })).tono).toBe('falla');
  });

  it('una lección en línea con el post por aprobar se marca para atender', () => {
    const c = leccion({ estado: 'lista', publicada: true, post: { estado: 'por_aprobar', texto: 'x', liga: null } });
    expect(enLinea(c)).toBe(true);
    expect(estadoLeccion(c)).toEqual({ texto: 'En línea · revisa el post', tono: 'atender', atender: true });
    expect(estadoLeccion({ ...c, post: { estado: 'publicado', texto: 'x', liga: null } }).texto).toBe('En línea');
    expect(estadoLeccion({ ...c, post: { estado: 'omitido', texto: null, liga: null } }).tono).toBe('listo');
  });

  it('distingue retirada de archivada', () => {
    const retirada = leccion({ archivada_en: '2026-12-02', operacion: { tipo: 'retirar', estado: 'hecha', pasos: [] } });
    expect(estaRetirada(retirada)).toBe(true);
    expect(estadoLeccion(retirada).texto).toBe('Retirada');
    expect(estadoLeccion(leccion({ archivada_en: '2026-12-02' })).texto).toBe('Archivada');
  });

  it('un estado desconocido se pinta tal cual', () => {
    expect(estadoLeccion(leccion({ estado: 'otro' })).texto).toBe('otro');
    expect(etiquetaPaso('paso_nuevo')).toBe('paso_nuevo');
  });
});

describe('agrupar', () => {
  const familias = [
    { nombre: 'Claude', cursos: ['Claude 101', 'Claude Cowork'] },
    { nombre: 'Marketing', cursos: ['Blotato'] },
  ];

  it('sigue el orden de familias, ordena por lugar y deja los cursos vacíos', () => {
    const g = agrupar(
      [leccion({ id: 'b', numero: 2 }), leccion({ id: 'a', numero: 1, estado: 'subido', duracion_s: 60 }), leccion({ id: 'c', curso: 'Blotato', estado: 'lista', publicada: true })],
      familias,
    );
    expect(g.map((x) => x.familia)).toEqual(['Claude', 'Marketing']);
    expect(g[0]!.cursos.map((c) => c.curso)).toEqual(['Claude 101', 'Claude Cowork']);
    expect(g[0]!.cursos[0]!.lecciones.map((c) => c.id)).toEqual(['a', 'b']);
    expect(g[0]!.cursos[0]!.atender).toBe(2);
    expect(g[0]!.cursos[1]!.lecciones).toEqual([]);
    expect(g[1]!.cursos[0]!.atender).toBe(0);
  });

  it('no esconde una lección de un curso fuera de la lista, y deja fuera las clases sueltas', () => {
    const g = agrupar([leccion({ curso: 'Curso viejo' }), leccion({ id: 'r6', curso: null })], familias);
    expect(g.at(-1)).toEqual({ familia: null, cursos: [{ curso: 'Curso viejo', lecciones: [expect.objectContaining({ curso: 'Curso viejo' })], atender: 1, sinSkool: 0 }] });
    expect(g.flatMap((x) => x.cursos).flatMap((c) => c.lecciones).some((c) => c.id === 'r6')).toBe(false);
  });
});

describe('el alta', () => {
  it('el lugar que sigue es por curso', () => {
    const clases = [leccion({ numero: 3 }), leccion({ numero: 7, curso: 'Otro' })];
    expect(lugarSiguiente(clases, 'Claude 101', L)).toBe('4');
    expect(lugarSiguiente(clases, 'Nuevo', L)).toBe('1');
    expect(lugarSiguiente([leccion({ numero: 999 })], 'Claude 101', L)).toBe('');
  });

  it('valida lo mínimo y arma el cuerpo con curso', () => {
    expect(validarLeccion({ familia: '', curso: '', titulo: ' ', lugar: 'x' }, L, false)).toEqual({
      curso: 'Elige el curso de la lección.',
      titulo: 'Escribe el título de la lección.',
      lugar: 'Escribe el lugar en el curso: un número entero, como 5.',
      archivo: 'Elige el video de la lección.',
    });
    expect(validarLeccion({ familia: 'Claude', curso: 'Claude 101', titulo: 'Hola', lugar: '1000' }, L, true)).toEqual({ lugar: 'El lugar va de 1 a 999.' });
    expect(cuerpoLeccion({ familia: 'Claude', curso: 'Claude 101', titulo: ' Hola ', lugar: ' 4 ' }, 'k')).toEqual({
      clave: 'k', numero: 4, titulo: 'Hola', origen: 'archivo', curso: 'Claude 101',
    });
  });

  it('el tope de una grabación es el de Loom (4 GB) cuando el servidor lo dice', () => {
    expect(limitesGrabacion(L).max_bytes).toBe(4e9);
    const { max_bytes_grabacion: _, ...sin } = L;
    expect(limitesGrabacion(sin).max_bytes).toBe(L.max_bytes);
  });
});

describe('el costo', () => {
  it('se escribe en dólares, nunca en centavos', () => {
    expect(dolares(0.31)).toBe('$0.31 dólares');
    expect(dolares(1.249)).toBe('$1.25 dólares');
    expect(dolares(0.004)).toBe('$0.004 dólares');
    expect(dolares(0)).toBe('$0.00 dólares');
    expect(montoPartida({ concepto: 'pinecone', usd: null })).toBe('sin precio confirmado');
    expect(montoPartida({ concepto: 'subir_loom', usd: 0 })).toBe('sin costo');
    // un concepto nuevo de G3 se nombra como su paso, nunca con la clave
    expect(etiquetaPartida('subir_loom')).toBe('Subir a Loom');
    expect(etiquetaPartida('algo_nuevo')).toBe('algo_nuevo');
    expect(enLista(['pinecone', 'stickyhive'])).toBe('Pinecone y StickyHive');
    expect(enLista(['pinecone', 'stickyhive', 'resumir'])).toBe('Pinecone, StickyHive y el resumen');
  });

  it('lee el costo nuevo de un 409 costo_cambio y la sustituta de ya_se_sustituye', () => {
    const costo = { estimado_usd: 0.4, partidas: [], sin_precio: [] };
    expect(costoDelError(new ErrorApi(409, 'cambió', { codigo: 'costo_cambio', texto: 'cambió', costo }))).toEqual(costo);
    expect(costoDelError(new ErrorApi(409, 'x', { codigo: 'otro' }))).toBeNull();
    expect(sustitutaDelError(new ErrorApi(409, 'x', { codigo: 'ya_se_sustituye', sustituta: 'cl-9' }))).toBe('cl-9');
  });
});

describe('las llamadas', () => {
  afterEach(() => vi.unstubAllGlobals());

  function servidor(respuesta: unknown, estado = 200) {
    const f = vi.fn(async (_ruta: string, _init?: RequestInit) => new Response(JSON.stringify(respuesta), { status: estado, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', f);
    return f;
  }

  it('el ensayo no confirma; procesar manda el costo que se vio', async () => {
    const f = servidor({ clase: leccion({}), costo: { estimado_usd: 0.31, partidas: [], sin_precio: [] } });
    await ensayarProceso('cl-1');
    expect(f.mock.calls[0]![0]).toBe('/api/admin/clases/cl-1/procesar');
    expect(JSON.parse(String(f.mock.calls[0]![1]!.body))).toEqual({ confirmar: false });
    await procesarLeccion('cl-1', 0.31);
    expect(JSON.parse(String(f.mock.calls[1]![1]!.body))).toEqual({ confirmar: true, costo_visto_usd: 0.31 });
  });

  it('un curso nuevo manda familia y curso, y devuelve la lista nueva', async () => {
    const familias = [{ nombre: 'Claude', cursos: ['Claude 101', 'Claude Code'] }];
    const f = servidor({ familias });
    expect(await agregarCurso('Claude', 'Claude Code')).toEqual(familias);
    expect(f.mock.calls[0]![0]).toBe('/api/admin/clases/familias');
    expect(JSON.parse(String(f.mock.calls[0]![1]!.body))).toEqual({ familia: 'Claude', curso: 'Claude Code' });
  });

  it('si el servidor todavía no tiene la ruta de cursos, lo dice en palabras', async () => {
    servidor({ detail: 'Not Found' }, 404);
    await expect(agregarCurso('Claude', 'X')).rejects.toThrow(SIN_RUTA_CURSO);
    servidor({ detail: { codigo: 'curso_en_otra_familia', texto: 'Ese curso ya es de «Marketing».' } }, 409);
    await expect(agregarCurso('Claude', 'Blotato')).rejects.toThrow('Ese curso ya es de «Marketing».');
  });

  it('retirar manda el título escrito y un error trae el texto del servidor', async () => {
    servidor({ detail: { codigo: 'titulo_no_coincide', texto: 'El título que escribiste no es el de la clase.' } }, 422);
    await expect(retirarLeccion('cl-1', 'otro')).rejects.toThrow('El título que escribiste no es el de la clase.');
  });
});

describe('las importadas del catálogo (G2)', () => {
  const importada = (liga: string | null) => leccion({ origen: 'liga', estado: 'lista', publicada: true, liga, post: { estado: 'omitido', texto: null, liga: null } });

  it('la liga de relleno no es un enlace: falta llenarla', () => {
    expect(ligaSkool(importada('https://www.skool.com/POR-LLENAR-blotato-01'))).toBeNull();
    expect(faltaLigaSkool(importada('https://www.skool.com/POR-LLENAR-blotato-01'))).toBe(true);
    expect(faltaLigaSkool(importada(null))).toBe(true);
    expect(ligaSkool(importada('https://www.skool.com/aula/classroom/abc'))).toBe('https://www.skool.com/aula/classroom/abc');
    expect(faltaLigaSkool(leccion({}))).toBe(false); // una subida aquí no tiene liga todavía, y no se cuenta
    expect(estadoLeccion(importada(null)).texto).toBe('En línea');
    expect(agrupar([importada(null), importada('https://www.skool.com/x')], [{ nombre: 'Claude', cursos: ['Claude 101'] }])[0]!.cursos[0]!.sinSkool).toBe(1);
  });

  it('si ya tenía Loom, G2 deja en la liga la URL de Loom: no es de Skool, falta', () => {
    const loom = 'https://www.loom.com/share/abc';
    const c = { ...importada(loom), loom: { url: loom, visibilidad: 'workspace' } };
    expect(ligaSkool(c)).toBeNull();
    expect(faltaLigaSkool(c)).toBe(true);
    expect(camposEdicion(c).liga).toBe('');
    expect(cambiosEdicion(c, { ...camposEdicion(c), liga: 'https://www.skool.com/z' })).toEqual({ liga: 'https://www.skool.com/z' });
  });

  it('editar deja vacío el campo de una liga de relleno y solo manda lo que cambió', () => {
    const c = importada('https://www.skool.com/POR-LLENAR-x');
    const campos = camposEdicion(c);
    expect(campos).toEqual({ titulo: 'Uno', lugar: '1', liga: '' });
    expect(cambiosEdicion(c, campos)).toEqual({});
    expect(cambiosEdicion(c, { ...campos, liga: ' https://www.skool.com/y ', lugar: '4' })).toEqual({ numero: 4, liga: 'https://www.skool.com/y' });
    expect(cambiosEdicion(leccion({}), { titulo: 'Uno', lugar: '1', liga: 'https://x.com' })).toEqual({});
    expect(validarEdicion({ titulo: '', lugar: '0', liga: 'http://x' }, L)).toEqual({
      titulo: 'Escribe el título de la lección.',
      lugar: 'El lugar va de 1 a 999.',
      liga: 'La liga de Skool empieza con https://',
    });
  });
});

describe('el historial', () => {
  it('dice quién y qué, con el monto en dólares', () => {
    expect(lineaDeMovimiento({ accion: 'procesar', en: null, costo_usd: 0.31 })).toBe('Mandó a procesar (estimado: $0.31 dólares)');
    expect(lineaDeMovimiento({ accion: 'procesada', en: null, costo_usd: 0.29 })).toBe('Terminó de procesarse (costó $0.29 dólares)');
    expect(lineaDeMovimiento({ accion: 'nueva_accion', en: null })).toBe('nueva_accion');
    expect(quienHizo({ accion: 'x', en: null, por_nombre: 'Ana', por_correo: 'ana@ejemplo.com' })).toBe('Ana (ana@ejemplo.com)');
    expect(quienHizo({ accion: 'x', en: null, por: 'u1' })).toBe('un admin');
    expect(quienHizo({ accion: 'importar', en: null })).toBe('');
    // lo anota el worker al terminar, con el admin que mandó la operación
    expect(quienHizo({ accion: 'procesada', en: null, por: 'u1', por_correo: 'ana@ejemplo.com' })).toBe('ana@ejemplo.com');
    expect(lineaDeMovimiento({ accion: 'importar', en: null })).toBe('Se importó del catálogo');
  });
});

describe('la muestra', () => {
  it('trae familias, lecciones en cada estado y una retirada', () => {
    const vivas = muestraClases(false);
    expect(vivas.familias?.length).toBeGreaterThan(0);
    const g = agrupar(vivas.clases, vivas.familias ?? []);
    expect(g.every((x) => x.familia !== null)).toBe(true);
    const textos = vivas.clases.filter((c) => c.curso).map((c) => estadoLeccion(c).texto);
    expect(textos).toEqual(expect.arrayContaining(['En línea', 'En línea · revisa el post', 'Lista para procesar', 'Falló', 'Falta el video']));
    expect(muestraClases(true).clases.some(estaRetirada)).toBe(true);
  });
});

describe('el nombre de un curso nuevo', () => {
  const familias = [
    { nombre: 'Claude', cursos: ['Claude 101'] },
    { nombre: 'Marketing', cursos: ['Blotato'] },
  ];

  it('vacío o muy largo no va; espacios de más se limpian', () => {
    expect(revisarCursoNuevo('   ', 'Claude', familias)).toEqual({ error: 'Escribe el nombre del curso nuevo.' });
    expect('error' in revisarCursoNuevo('x'.repeat(81), 'Claude', familias)).toBe(true);
    expect(revisarCursoNuevo('  Claude   Code ', 'Claude', familias)).toEqual({ nombre: 'Claude Code' });
  });

  it('una familia nueva que ya existe se usa esa', () => {
    expect(revisarFamiliaNueva('  claude ', familias)).toEqual({ existe: 'Claude' });
    expect(revisarFamiliaNueva('Diseño', familias)).toEqual({ nombre: 'Diseño' });
    // como el servidor: la «ñ» escrita en dos partes (n + tilde) es la misma letra
    expect(revisarFamiliaNueva('Disen\u0303o', familias)).toEqual({ nombre: 'Diseño' });
    expect(revisarFamiliaNueva('', familias)).toEqual({ error: 'Escribe el nombre de la familia nueva.' });
    expect(revisarCursoNuevo('Claude 101', ' CLAUDE', familias)).toEqual({ existe: 'Claude 101' });
  });

  it('si ya está en esta familia se elige ese; si está en otra, no se puede', () => {
    expect(revisarCursoNuevo('claude 101', 'Claude', familias)).toEqual({ existe: 'Claude 101' });
    expect(revisarCursoNuevo('BLOTATO', 'Claude', familias)).toEqual({ error: '«Blotato» ya es un curso de la familia «Marketing».' });
  });
});

describe('lo que trae el worker (G3)', () => {
  const paso = (p: string, estado: string, error: string | null = null) => ({ paso: p, estado, error, intentos: 1 });

  it('el post en error dice por qué y que no se puede reintentar desde aquí', () => {
    const c = leccion({ estado: 'lista', post: { estado: 'error', texto: 'x', liga: null }, operacion: { tipo: 'nueva', estado: 'error', pasos: [paso('publicar_post', 'error', 'StickyHive no confirmó la publicación.')] } });
    expect(textoPostConError(c)).toBe('El post no se pudo publicar: StickyHive no confirmó la publicación. Todavía no se puede reintentar desde aquí; si hace falta, publícalo a mano en Skool.');
    expect(textoPostConError(leccion({ post: { estado: 'error', texto: 'x', liga: null } }))).toMatch(/^El post no se pudo publicar\. Todavía/);
  });

  it('una retirada dice si el retiro sigue, si falló y si el video quedó sin mover', () => {
    const op = (estado: string, pasos: ReturnType<typeof paso>[]) => ({ tipo: 'retirar', estado, pasos });
    expect(avisosDeRetiro(leccion({ operacion: op('en_curso', [paso('borrar_rag', 'en_curso')]) }))).toEqual([{ texto: 'Se está quitando de «Pregúntale a la clase», de Skool y de Loom.', error: false }]);
    expect(avisosDeRetiro(leccion({ operacion: op('error', [paso('borrar_post', 'error', 'Bórralo a mano en Skool.')]) }))[0]).toEqual({
      texto: 'El retiro falló en «Borrar el post»: Bórralo a mano en Skool. Todavía no se puede reintentar desde aquí; termínalo a mano.',
      error: true,
    });
    expect(avisosDeRetiro(leccion({ operacion: op('hecha', []), loom: { url: null, retirada: true, mover_pendiente: true } })).map((a) => a.error)).toEqual([false]);
    expect(avisosDeRetiro(leccion({ operacion: op('hecha', []) }))).toEqual([]);
  });

  it('restaurar avisa que el video de Loom sigue privado', () => {
    expect(textoAlRestaurar(leccion({ loom: { url: null, retirada: true } }))).toMatch(/Su video de Loom sigue privado/);
    expect(textoAlRestaurar(leccion({}))).toBe('Si la restauras vuelve sin publicar: hay que procesarla otra vez.');
  });

  it('el historial del worker: retirada con su costo y el paso que falló', () => {
    expect(lineaDeMovimiento({ accion: 'retirada', en: null, costo_usd: 0 })).toBe('Terminó de retirarse (costó $0.00 dólares)');
    expect(lineaDeMovimiento({ accion: 'fallo', en: null, paso: 'subir_loom', costo_usd: 0.12 })).toBe('Falló en «Subir a Loom» (costó $0.12 dólares)');
    expect(tiempoDePaso({ estado: 'hecho', inicio: '2026-12-09T06:00:00Z', fin: '2026-12-09T06:03:10Z' })).toBe('3 min');
    expect(tiempoDePaso({ estado: 'en_curso', inicio: '2026-12-09T06:00:00Z' }, Date.parse('2026-12-09T06:00:40Z'))).toBe('lleva 40 s');
    expect(tiempoDePaso({ estado: 'pendiente' })).toBe('');
  });
});

describe('el post en tres partes', () => {
  const liga = 'https://www.loom.com/share/abc123';
  const texto = `Nueva clase en Vende: Título\n\nEl resumen.\nSegunda línea.\n\nTemas: a, b\n\n${liga}`;

  it('parte título, cuerpo y liga como los arma el worker', () => {
    expect(partirPost(texto)).toEqual({ titulo: 'Nueva clase en Vende: Título', cuerpo: 'El resumen.\nSegunda línea.\n\nTemas: a, b', liga });
  });

  it('sin liga al final, todo lo demás es cuerpo', () => {
    expect(partirPost('Título\n\nTexto con https://x.com en medio')).toEqual({ titulo: 'Título', cuerpo: 'Texto con https://x.com en medio', liga: '' });
  });

  it('vuelve a unirlo igual, y sin la liga si se quita', () => {
    expect(unirPost(partirPost(texto), true)).toBe(texto);
    expect(unirPost(partirPost(texto), false)).not.toContain(liga);
    expect(unirPost({ titulo: '  Dos\nlíneas ', cuerpo: '', liga }, true)).toBe(`Dos líneas\n\n${liga}`);
  });

  it('pide título y respeta los topes del servidor', () => {
    expect(faltaEnPost({ titulo: ' ', cuerpo: 'x', liga: '' }, true)).toMatch(/título/);
    expect(faltaEnPost({ titulo: 'a'.repeat(TITULO_POST_MAX + 1), cuerpo: '', liga: '' }, true)).toMatch(/200/);
    expect(faltaEnPost({ titulo: 'T', cuerpo: 'x'.repeat(POST_MAX), liga: '' }, true)).toMatch(/3000/);
    expect(faltaEnPost(partirPost(texto), true)).toBeNull();
  });
});

describe('la lección en el Aula de Skool (G4)', () => {
  const aula = (estado: string) => ({ pagina: 'p1', curso_id: 'c1', seccion: 's1', url: 'https://www.skool.com/irremplazables/classroom/abc?md=1', estado });
  const viva = (extra: Partial<Clase>) => leccion({ estado: 'lista', publicada: true, ...extra });

  it('nombra los pasos nuevos', () => {
    expect(etiquetaPaso('subir_aula')).toBe('Subir al Aula de Skool');
    expect(etiquetaPaso('retirar_aula')).toBe('Despublicar del Aula');
  });

  it('«Ver en Skool» sale de la página del Aula, salvo despublicada', () => {
    expect(ligaSkool(viva({ aula: aula('publicada') }))).toBe('https://www.skool.com/irremplazables/classroom/abc?md=1');
    expect(ligaSkool(viva({ aula: aula('borrador') }))).not.toBeNull();
    expect(ligaSkool(viva({ aula: aula('despublicada') }))).toBeNull();
    expect(ligaSkool(viva({ aula: { ...aula('publicada'), url: 'javascript:alert(1)' } }))).toBeNull();
  });

  it('dice si sigue como borrador o si nunca llegó al Aula', () => {
    expect(lineaDelAula(viva({ aula: aula('publicada') }))).toBeNull();
    expect(lineaDelAula(leccion({ estado: 'procesando', aula: aula('borrador') }))).toMatch(/se publica al terminar/);
    expect(lineaDelAula(leccion({ estado: 'error', aula: aula('borrador') }))).toMatch(/todavía no la ven/);
    expect(lineaDelAula(viva({}))).toMatch(/Agrégala a mano/);
    expect(lineaDelAula(leccion({ estado: 'subido' }))).toBeNull();
    expect(lineaDelAula(viva({ origen: 'liga', liga: 'https://www.skool.com/irremplazables/classroom/x' }))).toBeNull();
  });

  it('el retiro avisa si el OS no la subió al Aula, y restaurar no la republica', () => {
    const op = (estado: string) => ({ tipo: 'retirar', estado: 'hecha', cursos: [], pasos: [{ paso: 'retirar_aula', estado, error: null, intentos: 0 }] });
    expect(avisosDeRetiro(leccion({ operacion: op('omitido') })).map((a) => a.texto)).toContain('El OS no la subió al Aula de Skool: si está ahí, despublícala a mano.');
    expect(avisosDeRetiro(leccion({ operacion: op('hecho') }))).toEqual([]);
    expect(textoAlRestaurar(leccion({ aula: aula('despublicada') }))).toMatch(/sigue despublicada: publícala a mano/);
  });

  it('el alta manda la carpeta solo si el curso la elige; vacía es la raíz', () => {
    const base = { familia: 'Automatizaciones', curso: 'Vende 24/7 en WhatsApp', titulo: 'T', lugar: '18' };
    expect(cuerpoLeccion(base, 'k')).not.toHaveProperty('seccion');
    expect(cuerpoLeccion({ ...base, seccion: '' }, 'k').seccion).toBeNull();
    expect(cuerpoLeccion({ ...base, seccion: 'sec-chicas' }, 'k').seccion).toBe('sec-chicas');
  });
});

