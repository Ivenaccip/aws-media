// Grabaciones · Clases en el OS (R6, OS·69): las clases SUELTAS (sin curso del Aula; las lecciones están en Grabaciones.tsx). Aquí el
// dueño da de alta las clases y sube el video de cada una, sobre
// `/api/admin/clases` (el mismo back de la pestaña «4 · Clases» del Estudio, sin cambiarlo). Esta rebanada NO gasta nada: crear,
// listar y editar; subir el video a S3 con una URL firmada, confirmar que llegó y medir cuánto dura; cancelar; la vista previa;
// archivar (borrado suave) y restaurar. Es la base de Grabaciones (OS·69.1): RAG, Loom y el post llegan encima de esta lista.
//
// El panel la deja montada (oculta) al cambiar de sección: la subida en curso y el formulario a medias no se pierden.
// Sin API detrás (el OS solo con Vite) enseña la muestra, sin aviso, como el resto del panel.
import { Plus, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { Ayuda, Boton, Err } from '../../components/ui';
import { muestraClases } from '../../data/muestraAdmin';
import {
  archivarClase,
  cargarClases,
  esSinApi,
  estaArchivada,
  numeroSiguiente,
  ordenar,
  restaurarClase,
  type Clase,
  type LimitesClases,
  type ListaClases,
} from '../../lib/admin/clases';
import { FormularioClase } from './FormularioClase';
import { TarjetaArchivada, TarjetaClase, idArchivarDe, idEditarDe, idTituloDe } from './TarjetaClase';

type Carga = { tipo: 'cargando' } | { tipo: 'error'; mensaje: string } | { tipo: 'listo'; clases: Clase[]; limites: LimitesClases };

type Archivadas = { tipo: 'cargando' } | { tipo: 'error'; mensaje: string } | { tipo: 'listo'; clases: Clase[] };

type Formulario = { modo: 'nueva' } | { modo: 'editar'; id: string };

const ID_NUEVA = 'clases-nueva';
const ID_TITULO = 'clases-titulo';

const mensajeDe = (e: unknown, respaldo: string) => (e instanceof Error && e.message ? e.message : respaldo);

/** El mismo mapa sin la llave `id`. */
const sinLlave = (m: Record<string, string>, id: string) => Object.fromEntries(Object.entries(m).filter(([k]) => k !== id));

// Las lecciones del Aula (con curso) son de Grabaciones.tsx: aquí solo las clases sueltas de R6.
const suelta = (c: Clase) => !c.curso;

const vivas = (l: ListaClases): Carga => ({ tipo: 'listo', clases: ordenar(l.clases.filter((x) => suelta(x) && !estaArchivada(x))), limites: l.limites });

/** La lista: del API; sin API detrás, la muestra. Un error del servidor (401, 403, 503…) se dice tal cual. */
async function traer(archivadas: boolean, senal: AbortSignal): Promise<ListaClases> {
  try {
    return await cargarClases(archivadas, senal);
  } catch (e) {
    if (esSinApi(e)) return muestraClases(archivadas);
    throw e;
  }
}

const abortado = (e: unknown) => e instanceof DOMException && e.name === 'AbortError';

export function Clases() {
  const [carga, setCarga] = useState<Carga>({ tipo: 'cargando' });
  const [intento, setIntento] = useState(0);
  const [refrescando, setRefrescando] = useState(false);
  const [formulario, setFormulario] = useState<Formulario | null>(null);
  const [verArchivadas, setVerArchivadas] = useState(false);
  const [archivadas, setArchivadas] = useState<Archivadas>({ tipo: 'cargando' });
  const [pedirArchivadas, setPedirArchivadas] = useState(0);
  const [paraArchivar, setParaArchivar] = useState<string | null>(null);
  const [archivando, setArchivando] = useState<string | null>(null);
  const [restaurando, setRestaurando] = useState<string | null>(null);
  // por qué falló archivar o restaurar, en la tarjeta que se tocó
  const [fallos, setFallos] = useState<Record<string, string>>({});
  const [anuncio, setAnuncio] = useState('');
  // «Editar» sobre un formulario con cambios sin guardar: la clase que se quiere editar, esperando el sí de la persona
  const [paraEditar, setParaEditar] = useState<Clase | null>(null);
  const sucio = useRef(false);
  const refrescar = useRef<AbortController | null>(null);
  // a dónde va el foco tras el próximo pintado: nunca se queda en <body> al cerrar el formulario o una confirmación
  const foco = useRef<string | null>(null);
  const trabajando = useRef(false);

  // la lista, al abrir la sección (y con «Intentar otra vez»)
  useEffect(() => {
    const c = new AbortController();
    traer(false, c.signal).then(
      (l) => setCarga(vivas(l)),
      (e: unknown) => {
        if (!abortado(e)) setCarga({ tipo: 'error', mensaje: mensajeDe(e, 'No pudimos cargar las clases.') });
      },
    );
    return () => c.abort();
  }, [intento]);

  // volver a pedir la lista SIN pasar por «Leyendo…» ni perderla si falla: lo anterior se queda a media luz mientras llega
  const recargar = useCallback(() => {
    refrescar.current?.abort();
    const c = new AbortController();
    refrescar.current = c;
    setRefrescando(true);
    traer(false, c.signal)
      .then(
        (l) => setCarga(vivas(l)),
        () => {
          /* sin lista nueva se queda la que había */
        },
      )
      .finally(() => {
        if (refrescar.current === c) setRefrescando(false);
      });
  }, []);
  useEffect(() => () => refrescar.current?.abort(), []);

  // las archivadas solo se piden cuando se prenden (o al archivar con ellas a la vista)
  useEffect(() => {
    if (!verArchivadas) return;
    const c = new AbortController();
    traer(true, c.signal).then(
      (l) => setArchivadas({ tipo: 'listo', clases: l.clases.filter(suelta) }),
      (e: unknown) => {
        if (!abortado(e)) setArchivadas({ tipo: 'error', mensaje: mensajeDe(e, 'No pudimos cargar las archivadas.') });
      },
    );
    return () => c.abort();
  }, [verArchivadas, pedirArchivadas]);

  useEffect(() => {
    const id = foco.current;
    if (!id) return;
    foco.current = null;
    document.getElementById(id)?.focus();
  });

  const reemplazar = useCallback((c: Clase) => {
    setCarga((prev) => {
      if (prev.tipo !== 'listo') return prev;
      const esta = prev.clases.some((x) => x.id === c.id);
      return { ...prev, clases: ordenar(esta ? prev.clases.map((x) => (x.id === c.id ? c : x)) : [...prev.clases, c]) };
    });
  }, []);

  function reintentar() {
    setCarga({ tipo: 'cargando' });
    setIntento((n) => n + 1);
  }

  function actualizar() {
    recargar();
    if (verArchivadas) setPedirArchivadas((n) => n + 1);
  }

  function alternarArchivadas(activo: boolean) {
    setVerArchivadas(activo);
    if (activo) {
      setArchivadas({ tipo: 'cargando' });
      setPedirArchivadas((n) => n + 1);
    }
  }

  function cerrarFormulario(enfocar: string) {
    foco.current = enfocar;
    setParaEditar(null);
    setFormulario(null);
  }

  function alGuardar(c: Clase) {
    const era = formulario?.modo === 'editar';
    reemplazar(c);
    setAnuncio(era ? `Clase ${c.numero} guardada.` : `Clase ${c.numero} creada. Ya puedes subir su video.`);
    cerrarFormulario(idTituloDe(c));
  }

  async function archivar(c: Clase) {
    if (trabajando.current) return;
    trabajando.current = true;
    setFallos((f) => sinLlave(f, c.id));
    setArchivando(c.id);
    try {
      await archivarClase(c.id);
      setParaArchivar(null);
      setCarga((prev) => (prev.tipo === 'listo' ? { ...prev, clases: prev.clases.filter((x) => x.id !== c.id) } : prev));
      if (formulario?.modo === 'editar' && formulario.id === c.id) setFormulario(null);
      if (verArchivadas) setPedirArchivadas((n) => n + 1);
      setAnuncio(`Clase ${c.numero} archivada. No se borró nada: puedes restaurarla.`);
      foco.current = ID_TITULO;
    } catch (e) {
      setFallos((f) => ({ ...f, [c.id]: mensajeDe(e, 'No se pudo archivar la clase. Inténtalo otra vez.') }));
    } finally {
      trabajando.current = false;
      setArchivando(null);
    }
  }

  async function restaurar(c: Clase) {
    if (trabajando.current) return;
    trabajando.current = true;
    setFallos((f) => sinLlave(f, c.id));
    setRestaurando(c.id);
    try {
      const vuelta = await restaurarClase(c.id);
      reemplazar(vuelta);
      setArchivadas((prev) => (prev.tipo === 'listo' ? { tipo: 'listo', clases: prev.clases.filter((x) => x.id !== c.id) } : prev));
      setAnuncio(`Clase ${c.numero} restaurada.`);
      foco.current = idTituloDe(vuelta);
    } catch (e) {
      setFallos((f) => ({ ...f, [c.id]: mensajeDe(e, 'No se pudo restaurar la clase. Inténtalo otra vez.') }));
    } finally {
      trabajando.current = false;
      setRestaurando(null);
    }
  }

  const marcarSucio = useCallback((si: boolean) => {
    sucio.current = si;
  }, []);

  /** «Editar» de una tarjeta. Con otro formulario abierto y cambios sin guardar, primero se pregunta. */
  function pedirEditar(c: Clase) {
    if (formulario?.modo === 'editar' && formulario.id === c.id) return;
    if (formulario && sucio.current) {
      setParaEditar(c);
      return;
    }
    setFormulario({ modo: 'editar', id: c.id });
  }

  const listo = carga.tipo === 'listo' ? carga : null;
  const aEditar = formulario?.modo === 'editar' && listo ? (listo.clases.find((c) => c.id === formulario.id) ?? null) : null;
  const enElFormulario = aEditar ? `Editar la clase ${aEditar.numero}` : 'Nueva clase';
  const idsVivas = new Set(listo?.clases.map((c) => c.id));
  // lo archivado es lo que `?archivadas=1` trae y la lista de las vivas no tiene; la archivada más reciente primero
  const archivadasAMostrar = archivadas.tipo === 'listo' ? archivadas.clases.filter((c) => !idsVivas.has(c.id)) : [];

  return (
    <section aria-labelledby={ID_TITULO} className="cls">
      <h2 id={ID_TITULO} tabIndex={-1} className="cls-sr">
        Clases
      </h2>
      <div className="adm-acciones">
        <label className="cls-check">
          <input type="checkbox" checked={verArchivadas} onChange={(e) => alternarArchivadas(e.target.checked)} />
          Ver archivadas
        </label>
        <span className="sp" />
        <Boton tam="sm" v="ghost" ico={RefreshCw} onClick={actualizar} aria-busy={refrescando} disabled={!listo}>
          Actualizar
        </Boton>
        {listo && !formulario && (
          <Boton id={ID_NUEVA} tam="sm" v="primary" ico={Plus} onClick={() => setFormulario({ modo: 'nueva' })}>
            Nueva clase
          </Boton>
        )}
      </div>

      {carga.tipo === 'cargando' && (
        <p className="sub" role="status">
          Leyendo…
        </p>
      )}
      {carga.tipo === 'error' && (
        <div className="adm-vacio">
          <Err>{carga.mensaje}</Err>
          <Boton tam="sm" ico={RefreshCw} onClick={reintentar}>
            Intentar otra vez
          </Boton>
        </div>
      )}

      {listo && (
        <div className={refrescando ? 'adm-cargando' : undefined} aria-busy={refrescando}>
          {paraEditar && (
            <div className="card cls-confirma" role="alertdialog" aria-labelledby="clases-dejar" aria-describedby="clases-dejar-d">
              <b id="clases-dejar">¿Dejar lo que estás escribiendo?</b>
              <p id="clases-dejar-d" className="sm sec">
                Tienes cambios sin guardar en «{enElFormulario}». Si sigues, se pierden.
              </p>
              <div className="cls-acc">
                <button
                  type="button"
                  className="btn primary sm"
                  onClick={() => {
                    const c = paraEditar;
                    setParaEditar(null);
                    setFormulario({ modo: 'editar', id: c.id });
                  }}
                >
                  Editar la clase {paraEditar.numero}
                </button>
                <button type="button" className="btn ghost sm" onClick={() => setParaEditar(null)}>
                  Seguir escribiendo
                </button>
              </div>
            </div>
          )}

          {formulario && (
            <FormularioClase
              key={formulario.modo === 'editar' ? formulario.id : 'nueva'}
              limites={listo.limites}
              clase={aEditar}
              numeroSugerido={numeroSiguiente(listo.clases, listo.limites)}
              alGuardar={alGuardar}
              alCancelar={() => cerrarFormulario(aEditar ? idEditarDe(aEditar) : ID_NUEVA)}
              alCambiarSucio={marcarSucio}
            />
          )}

          {listo.clases.length === 0 ? (
            !formulario && (
              <div className="card cls-vacio">
                <b>Todavía no hay clases</b>
                <p className="sm sec">Crea la primera con «Nueva clase»: le pones número y título, y luego subes su video.</p>
              </div>
            )
          ) : (
            <ul className="cls-lista" aria-label="Clases">
              {listo.clases.map((c) => (
                <li key={c.id}>
                  <TarjetaClase
                    clase={c}
                    limites={listo.limites}
                    alClase={reemplazar}
                    alRecargar={recargar}
                    alEditar={() => pedirEditar(c)}
                    alArchivar={() => setParaArchivar(c.id)}
                    aviso={fallos[c.id] ?? null}
                    confirmar={
                      paraArchivar === c.id && (
                        <ConfirmarArchivar
                          clase={c}
                          archivando={archivando === c.id}
                          alConfirmar={() => void archivar(c)}
                          alCancelar={() => {
                            foco.current = idArchivarDe(c);
                            setParaArchivar(null);
                          }}
                        />
                      )
                    }
                  />
                </li>
              ))}
            </ul>
          )}

          {verArchivadas && (
            <div className="cls-archivadas">
              <h2 className="eb">Archivadas</h2>
              {archivadas.tipo === 'cargando' && (
                <p role="status" className="sub">
                  Leyendo las archivadas…
                </p>
              )}
              {archivadas.tipo === 'error' && (
                <div className="adm-vacio">
                  <Err>{archivadas.mensaje}</Err>
                  <Boton tam="sm" ico={RefreshCw} onClick={() => alternarArchivadas(true)}>
                    Intentar otra vez
                  </Boton>
                </div>
              )}
              {archivadas.tipo === 'listo' &&
                (archivadasAMostrar.length === 0 ? (
                  <p className="sub">No hay clases archivadas.</p>
                ) : (
                  <ul className="cls-lista" aria-label="Clases archivadas">
                    {archivadasAMostrar.map((c) => (
                      <li key={c.id}>
                        <TarjetaArchivada clase={c} restaurando={restaurando === c.id} alRestaurar={() => void restaurar(c)} aviso={fallos[c.id] ?? null} />
                      </li>
                    ))}
                  </ul>
                ))}
            </div>
          )}

          <Ayuda>Subir, confirmar y medir un video no cuesta nada. Archivar no borra el video: se puede restaurar.</Ayuda>
        </div>
      )}

      <div role="status" aria-live="polite" aria-atomic="true" className="cls-sr">
        {anuncio}
      </div>
    </section>
  );
}

/** «¿Archivar la clase N?», dentro de la tarjeta: el foco entra al botón de confirmar al abrirse. */
function ConfirmarArchivar({ clase, archivando, alConfirmar, alCancelar }: { clase: Clase; archivando: boolean; alConfirmar: () => void; alCancelar: () => void }) {
  const si = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    si.current?.focus();
  }, []);
  const id = `clase-${clase.id}-confirma`;
  return (
    <div className="cls-confirma" role="alertdialog" aria-labelledby={`${id}-t`} aria-describedby={`${id}-d`}>
      <b id={`${id}-t`}>¿Archivar la clase {clase.numero}?</b>
      <p id={`${id}-d`} className="sm sec">
        Deja de aparecer en la lista. No se borra nada y se puede restaurar.
      </p>
      <div className="cls-acc">
        <button ref={si} type="button" className="btn inverse sm" disabled={archivando} aria-busy={archivando} onClick={alConfirmar}>
          {archivando ? 'Archivando…' : 'Archivar'}
        </button>
        <button type="button" className="btn ghost sm" disabled={archivando} onClick={alCancelar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}
