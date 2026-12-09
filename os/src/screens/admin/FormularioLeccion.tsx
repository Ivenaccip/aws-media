// Subir una grabación (OS·69.1): Familia → Curso → Título → Lugar en el curso → Video. Nada más: el resumen, la liga de Loom y el
// post los prepara el flujo cuando la lección se manda a procesar (con el costo a la vista antes).
//
// «Crear y subir» da de alta la lección (POST /api/admin/clases con `curso`, en borrador) y le entrega el archivo a su tarjeta, que
// lo sube como siempre (permiso → S3 → confirmar → medir). La clave hace idempotente el doble clic, como en R6.
//
// Los cursos salen de `familias` (la lista del catálogo, en la tabla). Crear un curso o una familia nuevos desde aquí espera la ruta
// que se le pidió a «Fase 1 y RAG».
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';

import { Ayuda, Err } from '../../components/ui';
import { aceptar, claveNueva, codigoDe, crearClase, largo, motivoDeRechazo, tamano, type Clase, type LimitesClases } from '../../lib/admin/clases';
import {
  CAMPO_DEL_ERROR_LECCION,
  cuerpoLeccion,
  limitesGrabacion,
  lugarSiguiente,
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
  alCancelar: () => void;
}

const familiaDe = (familias: Familia[], curso: string | undefined) => (curso ? (familias.find((f) => f.cursos.includes(curso))?.nombre ?? '') : '');

export function FormularioLeccion({ limites, familias, clases, cursoInicial, alCrear, alCancelar }: PropsFormularioLeccion) {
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
  const [archivo, setArchivo] = useState<File | null>(null);
  const [errores, setErrores] = useState<ErroresLeccion>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [clave] = useState(claveNueva);
  const vuela = useRef(false);
  const refs = {
    familia: useRef<HTMLSelectElement>(null),
    curso: useRef<HTMLSelectElement>(null),
    titulo: useRef<HTMLInputElement>(null),
    lugar: useRef<HTMLInputElement>(null),
    archivo: useRef<HTMLInputElement>(null),
  };

  useEffect(() => {
    (cursoInicial ? refs.titulo : refs.familia).current?.focus();
    // solo al abrir
  }, []);

  const cursos = familias.find((f) => f.nombre === campos.familia)?.cursos ?? [];
  const sinCatalogo = familias.length === 0;

  function limpiar(k: keyof ErroresLeccion) {
    setErrores((e) => (e[k] ? { ...e, [k]: undefined } : e));
    setGeneral(null);
  }

  function elegirFamilia(familia: string) {
    const lista = familias.find((f) => f.nombre === familia)?.cursos ?? [];
    // con un solo curso en la familia, ya está elegido
    const curso = lista.length === 1 ? lista[0]! : '';
    setCampos((c) => ({ ...c, familia, curso, lugar: curso && !lugarTocado ? lugarSiguiente(clases, curso, l) : lugarTocado ? c.lugar : '' }));
    limpiar('familia');
    limpiar('curso');
  }

  function elegirCurso(curso: string) {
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
    const orden: (keyof ErroresLeccion)[] = ['familia', 'curso', 'titulo', 'lugar', 'archivo'];
    const k = orden.find((x) => e[x]);
    if (k) refs[k].current?.focus();
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    if (vuela.current) return;
    const faltan = validarLeccion(campos, l, archivo !== null);
    const motivo = archivo ? motivoDeRechazo(archivo, l) : null;
    if (motivo) faltan.archivo = motivo;
    if (!campos.familia && !campos.curso) faltan.familia = 'Elige la familia del curso.';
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
      const nueva = await crearClase(cuerpoLeccion(campos, clave));
      alCrear(nueva, archivo!);
    } catch (e) {
      const texto = e instanceof Error ? e.message : String(e);
      const codigo = codigoDe(e);
      const campo = codigo ? CAMPO_DEL_ERROR_LECCION[codigo] : undefined;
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
  const ultimo = campos.curso ? Number(lugarSiguiente(clases, campos.curso, l)) - 1 : 0;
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
            <Campo id={f('familia')} etiqueta="Familia" error={errores.familia}>
              <select
                ref={refs.familia}
                id={f('familia')}
                className="in cls-in grb-sel"
                value={campos.familia}
                {...describe(f('familia'), errores.familia, false)}
                onChange={(e) => elegirFamilia(e.target.value)}
              >
                <option value="">Elige la familia</option>
                {familias.map((x) => (
                  <option key={x.nombre} value={x.nombre}>
                    {x.nombre}
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={f('curso')} etiqueta="Curso" ayuda="Es la carpeta de la lección en Loom." error={errores.curso}>
              <select
                ref={refs.curso}
                id={f('curso')}
                className="in cls-in grb-sel"
                value={campos.curso}
                disabled={!campos.familia}
                {...describe(f('curso'), errores.curso, true)}
                onChange={(e) => elegirCurso(e.target.value)}
              >
                <option value="">{campos.familia ? 'Elige el curso' : 'Primero la familia'}</option>
                {cursos.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </Campo>
          </div>
          <div className="cls-form-fila">
            <Campo id={f('lugar')} etiqueta="Lugar en el curso" ayuda={campos.curso ? (ultimo > 0 ? `La última es la ${ultimo}.` : 'Es la primera del curso.') : undefined} error={errores.lugar}>
              <input
                ref={refs.lugar}
                id={f('lugar')}
                className="in cls-in"
                value={campos.lugar}
                inputMode="numeric"
                autoComplete="off"
                {...describe(f('lugar'), errores.lugar, Boolean(campos.curso))}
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
            El resumen, la liga de Loom y el post los prepara el flujo cuando mandes la lección a procesar. Antes de procesar ves cuánto
            cuesta y confirmas; el post no sale sin que lo apruebes.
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
