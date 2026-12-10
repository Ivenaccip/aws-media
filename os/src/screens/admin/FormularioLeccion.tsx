// Subir una grabación (OS·69.1): Familia → Curso → Título → Lugar en el curso → Video. Nada más: el resumen, la liga de Loom y el
// post los prepara el flujo cuando la lección se manda a procesar (con el costo a la vista antes).
//
// «Crear y subir» da de alta la lección (POST /api/admin/clases con `curso`, en borrador) y le entrega el archivo a su tarjeta, que
// lo sube como siempre (permiso → S3 → confirmar → medir). La clave hace idempotente el doble clic, como en R6.
//
// Los cursos salen de `familias` (la lista del catálogo, en la tabla). «+ Curso nuevo…» agrega uno a la familia elegida, y
// «+ Familia nueva…» crea la familia con ese curso (POST /api/admin/clases/familias), justo antes de dar de alta la lección; si el
// servidor todavía no tiene esa ruta, lo dice.
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';

import { Ayuda, Err } from '../../components/ui';
import { aceptar, claveNueva, codigoDe, crearClase, largo, motivoDeRechazo, tamano, type Clase, type LimitesClases, type SeccionAula } from '../../lib/admin/clases';
import {
  agregarCurso,
  CAMPO_DEL_ERROR_LECCION,
  CURSO_MAX,
  cuerpoLeccion,
  ERRORES_DE_CURSO,
  limitesGrabacion,
  lugarSiguiente,
  revisarCursoNuevo,
  revisarFamiliaNueva,
  validarLeccion,
  type CamposLeccion,
  type ErroresLeccion,
  type Familia,
} from '../../lib/admin/grabaciones';
import { Campo, describe } from './FormularioClase';

export interface PropsFormularioLeccion {
  limites: LimitesClases;
  familias: Familia[];
  /** Las lecciones vivas: de aquí sale el lugar que sigue en cada curso. */
  clases: Clase[];
  /** Para abrir el formulario con un curso ya elegido (el «Subir aquí» de un curso). */
  cursoInicial?: string | undefined;
  alCrear: (c: Clase, archivo: File) => void;
  /** El servidor agregó un curso: la lista de familias nueva. */
  alCambiarFamilias: (f: Familia[]) => void;
  alCancelar: () => void;
  /** G4: los cursos donde la carpeta del Aula de Skool se elige al subir, con sus opciones (del servidor). */
  seccionesAula?: Record<string, SeccionAula[]> | undefined;
}

/** El valor de la opción «+ Curso nuevo…» (no puede ser el nombre de un curso: lleva un carácter de control). */
const NUEVO = '\u0000nuevo';

const familiaDe = (familias: Familia[], curso: string | undefined) => (curso ? (familias.find((f) => f.cursos.includes(curso))?.nombre ?? '') : '');

export function FormularioLeccion({ limites, familias, clases, cursoInicial, alCrear, alCambiarFamilias, alCancelar, seccionesAula }: PropsFormularioLeccion) {
  const id = useId();
  const l = limitesGrabacion(limites);
  const [campos, setCampos] = useState<CamposLeccion>(() => ({
    familia: familiaDe(familias, cursoInicial),
    curso: cursoInicial ?? '',
    titulo: '',
    lugar: cursoInicial ? lugarSiguiente(clases, cursoInicial, l) : '',
  }));
  // el lugar se rellena solo al elegir curso, hasta que la persona lo cambia a mano
  const [lugarTocado, setLugarTocado] = useState(false);
  // «+ Curso nuevo…»: el nombre que se escribe; `null` mientras se elige de la lista
  const [nuevo, setNuevo] = useState<string | null>(null);
  // «+ Familia nueva…»: igual, y entonces el curso también es nuevo
  const [familiaNueva, setFamiliaNueva] = useState<string | null>(null);
  const [archivo, setArchivo] = useState<File | null>(null);
  // G4: la carpeta del Aula va pegada al curso en que se eligió; al cambiar de curso vuelve a la raíz
  const [carpeta, setCarpeta] = useState({ curso: '', id: '' });
  const [errores, setErrores] = useState<ErroresLeccion>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [clave] = useState(claveNueva);
  const vuela = useRef(false);
  const refs = {
    familia: useRef<HTMLSelectElement>(null),
    familiaNueva: useRef<HTMLInputElement>(null),
    curso: useRef<HTMLSelectElement>(null),
    nuevo: useRef<HTMLInputElement>(null),
    titulo: useRef<HTMLInputElement>(null),
    lugar: useRef<HTMLInputElement>(null),
    seccion: useRef<HTMLSelectElement>(null),
    archivo: useRef<HTMLInputElement>(null),
  };

  useEffect(() => {
    (cursoInicial ? refs.titulo : refs.familia).current?.focus();
    // solo al abrir
  }, []);

  const cursos = familias.find((f) => f.nombre === campos.familia)?.cursos ?? [];
  const sinCatalogo = familias.length === 0;
  const carpetas = nuevo === null && campos.curso ? seccionesAula?.[campos.curso] : undefined;
  const seccion = carpeta.curso === campos.curso ? carpeta.id : '';

  function limpiar(k: keyof ErroresLeccion) {
    setErrores((e) => (e[k] ? { ...e, [k]: undefined } : e));
    setGeneral(null);
  }

  function elegirFamilia(familia: string) {
    if (familia === NUEVO) {
      setFamiliaNueva('');
      setNuevo('');
      setCampos((c) => ({ ...c, familia: '', curso: '', lugar: lugarTocado ? c.lugar : '1' }));
      limpiar('familia');
      limpiar('curso');
      requestAnimationFrame(() => refs.familiaNueva.current?.focus());
      return;
    }
    setFamiliaNueva(null);
    const lista = familias.find((f) => f.nombre === familia)?.cursos ?? [];
    // con un solo curso en la familia, ya está elegido
    const curso = lista.length === 1 ? lista[0]! : '';
    setNuevo(null);
    setCampos((c) => ({ ...c, familia, curso, lugar: curso && !lugarTocado ? lugarSiguiente(clases, curso, l) : lugarTocado ? c.lugar : '' }));
    limpiar('familia');
    limpiar('curso');
  }

  function elegirCurso(curso: string) {
    if (curso === NUEVO) {
      setNuevo('');
      // un curso nuevo empieza en la 1
      setCampos((c) => ({ ...c, curso: '', lugar: lugarTocado ? c.lugar : '1' }));
      limpiar('curso');
      requestAnimationFrame(() => refs.nuevo.current?.focus());
      return;
    }
    setNuevo(null);
    setCampos((c) => ({ ...c, curso, lugar: lugarTocado ? c.lugar : curso ? lugarSiguiente(clases, curso, l) : '' }));
    limpiar('curso');
  }

  function elegirArchivo(a: File | null) {
    setArchivo(a);
    const motivo = a ? motivoDeRechazo(a, l) : null;
    setErrores(({ archivo: _, ...resto }) => (motivo ? { ...resto, archivo: motivo } : resto));
    setGeneral(null);
  }

  function llevarAlPrimero(e: ErroresLeccion) {
    const orden: (keyof ErroresLeccion)[] = ['familia', 'curso', 'seccion', 'titulo', 'lugar', 'archivo'];
    const k = orden.find((x) => e[x]);
    if (!k) return;
    if (k === 'familia' && familiaNueva !== null) refs.familiaNueva.current?.focus();
    else if (k === 'curso' && nuevo !== null) refs.nuevo.current?.focus();
    else refs[k].current?.focus();
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    if (vuela.current) return;
    // con familia o curso nuevos, primero se revisan sus nombres; los demás campos se validan como si ya existieran
    const revFamilia = familiaNueva !== null ? revisarFamiliaNueva(familiaNueva, familias) : null;
    const familia = !revFamilia ? campos.familia : 'error' in revFamilia ? '' : 'existe' in revFamilia ? revFamilia.existe : revFamilia.nombre;
    const revision = nuevo !== null ? revisarCursoNuevo(nuevo, familia, familias) : null;
    const curso = !revision ? campos.curso : 'error' in revision ? '' : 'existe' in revision ? revision.existe : revision.nombre;
    const faltan = validarLeccion({ ...campos, curso }, l, archivo !== null);
    if (revision && 'error' in revision) faltan.curso = revision.error;
    if (revFamilia && 'error' in revFamilia) faltan.familia = revFamilia.error;
    else if (nuevo !== null && !familia) faltan.familia = 'Elige la familia del curso nuevo.';
    const motivo = archivo ? motivoDeRechazo(archivo, l) : null;
    if (motivo) faltan.archivo = motivo;
    if (!familia && !curso && !faltan.familia) faltan.familia = 'Elige la familia del curso.';
    if (Object.keys(faltan).some((k) => faltan[k as keyof ErroresLeccion])) {
      setErrores(faltan);
      llevarAlPrimero(faltan);
      return;
    }
    vuela.current = true;
    setEnviando(true);
    setErrores({});
    setGeneral(null);
    try {
      if (revision && 'nombre' in revision) {
        try {
          alCambiarFamilias(await agregarCurso(familia, revision.nombre));
        } catch (e) {
          if (ERRORES_DE_CURSO.has(codigoDe(e) ?? '')) throw Object.assign(e as Error, { campo: 'curso' as const });
          throw e;
        }
      }
      // el curso ya existe (lo había o se acaba de crear): si el alta falla, reintentar no lo vuelve a pedir
      if (nuevo !== null) {
        setNuevo(null);
        setFamiliaNueva(null);
        setCampos((c) => ({ ...c, familia, curso }));
      }
      const nueva = await crearClase(cuerpoLeccion({ ...campos, curso, ...(carpetas && curso === campos.curso ? { seccion } : {}) }, clave));
      alCrear(nueva, archivo!);
    } catch (e) {
      const texto = e instanceof Error ? e.message : String(e);
      const codigo = codigoDe(e);
      const campo = (e as { campo?: 'curso' }).campo ?? (codigo ? CAMPO_DEL_ERROR_LECCION[codigo] : undefined);
      if (campo) {
        const e2: ErroresLeccion = { [campo]: texto };
        setErrores(e2);
        llevarAlPrimero(e2);
      } else {
        setGeneral(texto);
      }
    } finally {
      vuela.current = false;
      setEnviando(false);
    }
  }

  const idTitulo = `${id}-h`;
  const f = (k: string) => `${id}-${k}`;
  const ultimo = campos.curso && nuevo === null ? Number(lugarSiguiente(clases, campos.curso, l)) - 1 : 0;
  const hayCurso = Boolean(campos.curso) || nuevo !== null;
  return (
    <section aria-labelledby={idTitulo} className="card cls-form">
      <h2 id={idTitulo} className="cls-form-tit">
        Subir una grabación
      </h2>
      {sinCatalogo ? (
        <>
          <Err>Todavía no hay cursos en la lista: falta pasar el catálogo del Aula a la tabla. Sin curso no se puede dar de alta una lección.</Err>
          <div className="cls-form-pie">
            <button type="button" className="btn ghost sm" onClick={alCancelar}>
              Cerrar
            </button>
          </div>
        </>
      ) : (
        <form onSubmit={(e) => void enviar(e)} noValidate>
          <div className="cls-form-fila grb-fila">
            <Campo id={f('familia')} etiqueta="Familia" error={familiaNueva !== null ? undefined : errores.familia}>
              <select
                ref={refs.familia}
                id={f('familia')}
                className="in cls-in grb-sel"
                value={familiaNueva !== null ? NUEVO : campos.familia}
                {...describe(f('familia'), familiaNueva !== null ? undefined : errores.familia, false)}
                onChange={(e) => elegirFamilia(e.target.value)}
              >
                <option value="">Elige la familia</option>
                {familias.map((x) => (
                  <option key={x.nombre} value={x.nombre}>
                    {x.nombre}
                  </option>
                ))}
                <option value={NUEVO}>+ Familia nueva…</option>
              </select>
            </Campo>
            {familiaNueva !== null ? (
              <Campo
                id={f('familiaNueva')}
                etiqueta="Nombre de la familia nueva"
                ayuda={`Se agrega al final de la lista. ${largo(familiaNueva)} de ${CURSO_MAX}`}
                error={errores.familia}
              >
                <input
                  ref={refs.familiaNueva}
                  id={f('familiaNueva')}
                  className="in cls-in"
                  value={familiaNueva}
                  maxLength={CURSO_MAX}
                  autoComplete="off"
                  {...describe(f('familiaNueva'), errores.familia, true)}
                  onChange={(e) => {
                    setFamiliaNueva(e.target.value);
                    limpiar('familia');
                  }}
                />
              </Campo>
            ) : (
              <Campo id={f('curso')} etiqueta="Curso" ayuda="Es la carpeta de la lección en Loom." error={nuevo !== null ? undefined : errores.curso}>
                <select
                  ref={refs.curso}
                  id={f('curso')}
                  className="in cls-in grb-sel"
                  value={nuevo !== null ? NUEVO : campos.curso}
                  disabled={!campos.familia}
                  {...describe(f('curso'), nuevo !== null ? undefined : errores.curso, true)}
                  onChange={(e) => elegirCurso(e.target.value)}
                >
                  <option value="">{campos.familia ? 'Elige el curso' : 'Primero la familia'}</option>
                  {cursos.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                  {campos.familia && <option value={NUEVO}>+ Curso nuevo…</option>}
                </select>
              </Campo>
            )}
          </div>
          {nuevo !== null && (
            <Campo
              id={f('nuevo')}
              etiqueta="Nombre del curso nuevo"
              ayuda={`${familiaNueva !== null ? 'Es el primer curso de la familia nueva.' : `Se agrega a «${campos.familia}».`} La carpeta en Loom se crea al procesar la primera lección. ${largo(nuevo)} de ${CURSO_MAX}`}
              error={errores.curso}
            >
              <input
                ref={refs.nuevo}
                id={f('nuevo')}
                className="in cls-in"
                value={nuevo}
                maxLength={CURSO_MAX}
                autoComplete="off"
                {...describe(f('nuevo'), errores.curso, true)}
                onChange={(e) => {
                  setNuevo(e.target.value);
                  limpiar('curso');
                }}
              />
            </Campo>
          )}
          {carpetas && carpetas.length > 0 && (
            <Campo id={f('seccion')} etiqueta="Carpeta en el Aula de Skool" ayuda="Si no eliges, va a la raíz del curso." error={errores.seccion}>
              <select
                ref={refs.seccion}
                id={f('seccion')}
                className="in cls-in grb-sel"
                value={seccion}
                {...describe(f('seccion'), errores.seccion, true)}
                onChange={(e) => {
                  setCarpeta({ curso: campos.curso, id: e.target.value });
                  limpiar('seccion');
                }}
              >
                <option value="">La raíz del curso</option>
                {carpetas.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.titulo}
                  </option>
                ))}
              </select>
            </Campo>
          )}
          <div className="cls-form-fila">
            <Campo
              id={f('lugar')}
              etiqueta="Lugar en el curso"
              ayuda={hayCurso ? (ultimo > 0 ? `La última es la ${ultimo}.` : 'Es la primera del curso.') : undefined}
              error={errores.lugar}
            >
              <input
                ref={refs.lugar}
                id={f('lugar')}
                className="in cls-in"
                value={campos.lugar}
                inputMode="numeric"
                autoComplete="off"
                {...describe(f('lugar'), errores.lugar, hayCurso)}
                onChange={(e) => {
                  setLugarTocado(true);
                  setCampos((c) => ({ ...c, lugar: e.target.value }));
                  limpiar('lugar');
                }}
              />
            </Campo>
            <Campo id={f('titulo')} etiqueta="Título" ayuda={`${largo(campos.titulo)} de ${l.titulo_max}`} error={errores.titulo}>
              <input
                ref={refs.titulo}
                id={f('titulo')}
                className="in cls-in"
                value={campos.titulo}
                maxLength={l.titulo_max}
                autoComplete="off"
                {...describe(f('titulo'), errores.titulo, true)}
                onChange={(e) => {
                  setCampos((c) => ({ ...c, titulo: e.target.value }));
                  limpiar('titulo');
                }}
              />
            </Campo>
          </div>
          <Campo
            id={f('archivo')}
            etiqueta="Video"
            ayuda={archivo ? `${archivo.name} · ${tamano(archivo.size)}` : `${(l.extensiones ?? []).join(', ')} · hasta ${tamano(l.max_bytes)}`}
            error={errores.archivo}
          >
            <input
              ref={refs.archivo}
              id={f('archivo')}
              type="file"
              className="grb-archivo"
              accept={aceptar(l)}
              {...describe(f('archivo'), errores.archivo, true)}
              onChange={(e) => elegirArchivo(e.target.files?.[0] ?? null)}
            />
          </Campo>
          <Ayuda>
            El resumen, la liga de Loom y el post los prepara el flujo cuando mandes la lección a procesar. Antes de procesar ves cuánto cuesta y confirmas; el
            post no sale sin que lo apruebes.
          </Ayuda>
          {general && <Err>{general}</Err>}
          <div className="cls-form-pie">
            <button type="button" className="btn ghost sm" onClick={alCancelar} disabled={enviando}>
              Cancelar
            </button>
            <button type="submit" className="btn primary sm" disabled={enviando} aria-busy={enviando}>
              {enviando ? 'Creando…' : 'Crear y subir el video'}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
