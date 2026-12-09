// El formulario de una clase (nueva o por editar): Número · Título · Fecha de grabación · Para qué sirve · Liga de referencia.
// Una clase con liga NO lleva video (el servidor no deja que una clase con archivo lleve liga): con la liga puesta la clase se crea
// como liga, y al editar solo las clases-liga la muestran. Va en línea, en una tarjeta, y no en un diálogo.
//
// Cada formulario nuevo trae su «clave» (un UUID del navegador): un doble clic, o un reintento tras un corte de red, manda la
// MISMA clave y el servidor devuelve la misma clase en vez de crear otra. Los límites los dice el servidor; aquí solo se revisa lo
// mínimo y el texto de error del servidor se enseña tal cual, junto al campo que corresponde.
import { useEffect, useId, useImperativeHandle, useRef, useState, type FormEvent, type ReactNode, type Ref } from 'react';

import { Err } from '../../components/ui';
import {
  CAMPOS_VACIOS,
  CAMPO_DEL_ERROR,
  camposDe,
  claveNueva,
  codigoDe,
  crearClase,
  cuerpoCambios,
  cuerpoNuevo,
  editarClase,
  largo,
  validar,
  type CambiosClase,
  type Campos,
  type Clase,
  type ErroresCampos,
  type LimitesClases,
} from '../../lib/admin/clases';

export interface PropsFormularioClase {
  limites: LimitesClases;
  /** La clase que se edita; sin ella, es una clase nueva. */
  clase: Clase | null;
  /** Para una clase nueva: el número con que arranca el campo (el que sigue al último). */
  numeroSugerido?: string;
  alGuardar: (c: Clase) => void;
  alCancelar: () => void;
  /** Dice si hay algo escrito que se perdería. Se avisa al cambiar y al irse (`false`). */
  alCambiarSucio?: (sucio: boolean) => void;
  /** Se llena con el campo del número (el que recibe el foco al abrir). */
  refNumero?: Ref<HTMLInputElement | null>;
}

export function Campo({ id, etiqueta, ayuda, error, children }: { id: string; etiqueta: string; ayuda?: ReactNode; error?: string | undefined; children: ReactNode }) {
  return (
    <div className="cls-campo">
      <label className="lbl" htmlFor={id}>
        {etiqueta}
      </label>
      {children}
      {error && <p className="cls-err-campo" id={`${id}-err`}>{error}</p>}
      {ayuda && <p className="cls-ayuda-campo" id={`${id}-ayuda`}>{ayuda}</p>}
    </div>
  );
}

/** Los atributos de accesibilidad de un campo: inválido y a qué textos apunta. */
export const describe = (id: string, error: string | undefined, ayuda: boolean) => ({
  'aria-invalid': error ? true : undefined,
  'aria-describedby': [error ? `${id}-err` : '', ayuda ? `${id}-ayuda` : ''].filter(Boolean).join(' ') || undefined,
});

export function FormularioClase({ limites, clase, numeroSugerido, alGuardar, alCancelar, alCambiarSucio, refNumero }: PropsFormularioClase) {
  const id = useId();
  const inicial = clase ? camposDe(clase) : { ...CAMPOS_VACIOS, numero: numeroSugerido ?? '' };
  const [campos, setCampos] = useState<Campos>(inicial);
  const [base] = useState<Campos>(inicial);
  const [errores, setErrores] = useState<ErroresCampos>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  // una clave por formulario abierto: sobrevive a los reintentos y cambia solo con el siguiente «Nueva clase»
  const [clave] = useState(claveNueva);
  const vuela = useRef(false);
  const numero = useRef<HTMLInputElement>(null);
  const titulo = useRef<HTMLInputElement>(null);
  const fecha = useRef<HTMLInputElement>(null);
  const resumen = useRef<HTMLTextAreaElement>(null);
  const liga = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // en una clase nueva con número sugerido, lo primero por escribir es el título
    (clase || !numeroSugerido ? numero : titulo).current?.focus();
    // solo al abrir
  }, []);
  useImperativeHandle(refNumero, () => numero.current as HTMLInputElement, []);

  const sucio = (Object.keys(base) as Array<keyof Campos>).some((k) => campos[k] !== base[k]);
  useEffect(() => {
    alCambiarSucio?.(sucio);
  }, [sucio, alCambiarSucio]);
  useEffect(() => () => alCambiarSucio?.(false), [alCambiarSucio]);

  function poner(campo: keyof Campos, valor: string) {
    setCampos((c) => ({ ...c, [campo]: valor }));
    setErrores((e) => (e[campo] ? { ...e, [campo]: undefined } : e));
    setGeneral(null);
  }

  function llevarAlPrimero(e: ErroresCampos) {
    if (e.numero) numero.current?.focus();
    else if (e.titulo) titulo.current?.focus();
    else if (e.grabada_en) fecha.current?.focus();
    else if (e.resumen) resumen.current?.focus();
    else if (e.liga) liga.current?.focus();
  }

  // en una clase que ya es una liga, la liga es lo único que la hace clase: no se puede dejar vacía
  const ligaObligatoria = clase?.origen === 'liga';
  const hayLiga = !clase || ligaObligatoria; // una clase con archivo no lleva liga

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    // el candado va antes de cualquier await: dos clics seguidos no alcanzan a ver el estado nuevo de React
    if (vuela.current) return;
    const faltan = validar(campos, limites, ligaObligatoria);
    if (Object.keys(faltan).length) {
      setErrores(faltan);
      llevarAlPrimero(faltan);
      return;
    }
    let cambios: CambiosClase | null = null;
    if (clase) {
      cambios = cuerpoCambios(clase, campos);
      if (Object.keys(cambios).length === 0) {
        alCancelar();
        return;
      }
    }
    vuela.current = true;
    setEnviando(true);
    setErrores({});
    setGeneral(null);
    try {
      const guardada = clase && cambios ? await editarClase(clase.id, cambios) : await crearClase(cuerpoNuevo(campos, clave));
      alGuardar(guardada);
    } catch (e) {
      const texto = e instanceof Error ? e.message : String(e);
      const codigo = codigoDe(e);
      const campo = codigo ? CAMPO_DEL_ERROR[codigo] : undefined;
      if (campo) {
        const e2: ErroresCampos = { [campo]: texto };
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
  const f = (k: keyof Campos) => `${id}-${k}`;
  return (
    <section aria-labelledby={idTitulo} className="card cls-form">
      <h2 id={idTitulo} className="cls-form-tit">
        {clase ? `Editar la clase ${clase.numero}` : 'Nueva clase'}
      </h2>
      <form onSubmit={(e) => void enviar(e)} noValidate>
        <div className="cls-form-fila">
          <Campo id={f('numero')} etiqueta="Número de clase" ayuda="Es el «Clase N» que verá la persona." error={errores.numero}>
            <input
              ref={numero}
              id={f('numero')}
              className="in cls-in"
              value={campos.numero}
              inputMode="numeric"
              autoComplete="off"
              {...describe(f('numero'), errores.numero, true)}
              onChange={(e) => poner('numero', e.target.value)}
            />
          </Campo>
          <Campo id={f('titulo')} etiqueta="Título" ayuda={`${largo(campos.titulo)} de ${limites.titulo_max}`} error={errores.titulo}>
            <input
              ref={titulo}
              id={f('titulo')}
              className="in cls-in"
              value={campos.titulo}
              maxLength={limites.titulo_max}
              autoComplete="off"
              {...describe(f('titulo'), errores.titulo, true)}
              onChange={(e) => poner('titulo', e.target.value)}
            />
          </Campo>
        </div>
        <Campo id={f('grabada_en')} etiqueta="Fecha de grabación (opcional)" error={errores.grabada_en}>
          <input
            ref={fecha}
            id={f('grabada_en')}
            type="date"
            className="in cls-in cls-fecha"
            value={campos.grabada_en}
            {...describe(f('grabada_en'), errores.grabada_en, false)}
            onChange={(e) => poner('grabada_en', e.target.value)}
          />
        </Campo>
        <Campo id={f('resumen')} etiqueta="Para qué sirve (opcional)" ayuda={`${largo(campos.resumen)} de ${limites.resumen_max}`} error={errores.resumen}>
          <textarea
            ref={resumen}
            id={f('resumen')}
            rows={3}
            className="cls-ta"
            value={campos.resumen}
            maxLength={limites.resumen_max}
            {...describe(f('resumen'), errores.resumen, true)}
            onChange={(e) => poner('resumen', e.target.value)}
          />
        </Campo>
        {hayLiga && (
          <Campo
            id={f('liga')}
            etiqueta={ligaObligatoria ? 'Liga de referencia' : 'Liga de referencia (opcional)'}
            ayuda={
              ligaObligatoria
                ? 'Esta clase es solo una referencia: no lleva video que subir.'
                : 'Si la pones, la clase es solo una referencia y no lleva video que subir.'
            }
            error={errores.liga}
          >
            <input
              ref={liga}
              id={f('liga')}
              className="in cls-in"
              value={campos.liga}
              inputMode="url"
              autoComplete="off"
              {...(limites.liga_max ? { maxLength: limites.liga_max } : {})}
              {...describe(f('liga'), errores.liga, true)}
              onChange={(e) => poner('liga', e.target.value)}
            />
          </Campo>
        )}
        {general && <Err>{general}</Err>}
        <div className="cls-form-pie">
          <button type="button" className="btn ghost sm" onClick={alCancelar} disabled={enviando}>
            Cancelar
          </button>
          <button type="submit" className="btn primary sm" disabled={enviando} aria-busy={enviando}>
            {enviando ? 'Guardando…' : 'Guardar clase'}
          </button>
        </div>
      </form>
    </section>
  );
}
