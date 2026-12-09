// Grabaciones (OS·69.1): las lecciones del Aula, agrupadas familia → curso → lección, sobre `/api/admin/clases` con el contrato v1
// (docs/AULA-GRABACIONES.md). «Subir grabación» da de alta una lección y sube su video; cada tarjeta lleva lo demás (procesar con
// el costo a la vista, el post por aprobar, sustituir, retirar, el historial). Las clases sueltas de R6 (sin curso) siguen abajo,
// con su propia lista.
//
// · El panel la deja montada (oculta) al cambiar de sección: una subida en curso no se pierde.
// · Mientras algo se procesa o un post se publica, la lista se vuelve a pedir sola cada 20 s (solo con la pestaña a la vista).
// · Sin API detrás (el OS solo con Vite) enseña la muestra, sin aviso, como el resto del panel.
import { Plus, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Ayuda, Boton, Err } from "../../components/ui";
import { muestraClases } from "../../data/muestraAdmin";
import {
  cargarClases,
  esSinApi,
  restaurarClase,
  type Clase,
  type Familia,
  type LimitesClases,
  type ListaClases,
} from "../../lib/admin/clases";
import {
  agrupar,
  esLeccion,
  estaRetirada,
  type GrupoCurso,
} from "../../lib/admin/grabaciones";
import { Clases } from "./Clases";
import { FormularioLeccion } from "./FormularioLeccion";
import { Chip, idTituloDe } from "./TarjetaClase";
import { TarjetaLeccion } from "./TarjetaLeccion";

type Carga =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string }
  | {
      tipo: "listo";
      clases: Clase[];
      limites: LimitesClases;
      familias: Familia[];
    };

type Guardadas =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string }
  | { tipo: "listo"; clases: Clase[] };

const ID_TITULO = "grabaciones-titulo";
const ID_SUBIR = "grabaciones-subir";
const CADA_MS = 20_000;

const mensajeDe = (e: unknown, respaldo: string) =>
  e instanceof Error && e.message ? e.message : respaldo;
const abortado = (e: unknown) =>
  e instanceof DOMException && e.name === "AbortError";

async function traer(
  archivadas: boolean,
  senal: AbortSignal,
): Promise<ListaClases> {
  try {
    return await cargarClases(archivadas, senal);
  } catch (e) {
    if (esSinApi(e)) return muestraClases(archivadas);
    throw e;
  }
}

const vivas = (l: ListaClases): Carga => ({
  tipo: "listo",
  clases: l.clases.filter((c) => esLeccion(c) && !c.archivada_en),
  limites: l.limites,
  familias: l.familias ?? [],
});

/** Hay algo que avanza solo (el worker): vale la pena volver a pedir la lista. */
const avanzaSolo = (c: Clase) =>
  c.estado === "procesando" || c.post?.estado === "publicando";

const lecciones = (n: number) => (n === 1 ? "1 lección" : `${n} lecciones`);

export function Grabaciones() {
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);
  const [refrescando, setRefrescando] = useState(false);
  const [formulario, setFormulario] = useState<{ curso?: string } | null>(null);
  // el video elegido en el alta (o al sustituir), esperando a que su tarjeta se monte y lo suba
  const [pendientes, setPendientes] = useState<Record<string, File>>({});
  const [abiertos, setAbiertos] = useState<Set<string> | null>(null);
  const [verGuardadas, setVerGuardadas] = useState(false);
  const [guardadas, setGuardadas] = useState<Guardadas>({ tipo: "cargando" });
  const [pedirGuardadas, setPedirGuardadas] = useState(0);
  const [restaurando, setRestaurando] = useState<string | null>(null);
  const [fallos, setFallos] = useState<Record<string, string>>({});
  const [anuncio, setAnuncio] = useState("");
  const refrescar = useRef<AbortController | null>(null);
  const foco = useRef<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    traer(false, c.signal).then(
      (l) => setCarga(vivas(l)),
      (e: unknown) => {
        if (!abortado(e))
          setCarga({
            tipo: "error",
            mensaje: mensajeDe(e, "No pudimos cargar las grabaciones."),
          });
      },
    );
    return () => c.abort();
  }, [intento]);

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

  // al llegar la primera lista, se abren los cursos que esperan algo
  const listo = carga.tipo === "listo" ? carga : null;
  const grupos = useMemo(
    () => (listo ? agrupar(listo.clases, listo.familias) : []),
    [listo],
  );
  useEffect(() => {
    if (!listo || abiertos) return;
    setAbiertos(
      new Set(
        grupos
          .flatMap((g) => g.cursos)
          .filter((c) => c.atender > 0)
          .map((c) => c.curso),
      ),
    );
  }, [listo, grupos, abiertos]);

  // el worker avanza solo: mientras haya algo en curso, se vuelve a pedir la lista
  const enCurso = listo?.clases.some(avanzaSolo) ?? false;
  useEffect(() => {
    if (!enCurso) return;
    const t = window.setInterval(() => {
      if (!document.hidden) recargar();
    }, CADA_MS);
    return () => window.clearInterval(t);
  }, [enCurso, recargar]);

  useEffect(() => {
    if (!verGuardadas) return;
    const c = new AbortController();
    traer(true, c.signal).then(
      (l) =>
        setGuardadas({
          tipo: "listo",
          clases: l.clases.filter((x) => esLeccion(x) && x.archivada_en),
        }),
      (e: unknown) => {
        if (!abortado(e))
          setGuardadas({
            tipo: "error",
            mensaje: mensajeDe(e, "No pudimos cargar las retiradas."),
          });
      },
    );
    return () => c.abort();
  }, [verGuardadas, pedirGuardadas]);

  useEffect(() => {
    const id = foco.current;
    if (!id) return;
    foco.current = null;
    document.getElementById(id)?.focus();
  });

  const reemplazar = useCallback((c: Clase) => {
    setCarga((prev) => {
      if (prev.tipo !== "listo") return prev;
      const esta = prev.clases.some((x) => x.id === c.id);
      return {
        ...prev,
        clases: esta
          ? prev.clases.map((x) => (x.id === c.id ? c : x))
          : [...prev.clases, c],
      };
    });
  }, []);

  const abrir = (curso: string) =>
    setAbiertos((a) => new Set(a ?? []).add(curso));

  function alternarCurso(curso: string, abierto: boolean) {
    setAbiertos((a) => {
      const n = new Set(a ?? []);
      if (abierto) n.add(curso);
      else n.delete(curso);
      return n;
    });
  }

  function nueva(c: Clase, archivo: File) {
    setPendientes((p) => ({ ...p, [c.id]: archivo }));
    reemplazar(c);
    if (c.curso) abrir(c.curso);
    foco.current = idTituloDe(c);
  }

  function alCrear(c: Clase, archivo: File) {
    nueva(c, archivo);
    setFormulario(null);
    setAnuncio(
      `Lección ${c.numero} creada en ${c.curso}. Su video se está subiendo.`,
    );
  }

  function quitada(c: Clase, texto: string) {
    setCarga((prev) =>
      prev.tipo === "listo"
        ? { ...prev, clases: prev.clases.filter((x) => x.id !== c.id) }
        : prev,
    );
    if (verGuardadas) setPedirGuardadas((n) => n + 1);
    setAnuncio(texto);
    foco.current = ID_TITULO;
  }

  async function restaurar(c: Clase) {
    if (restaurando) return;
    setRestaurando(c.id);
    setFallos(({ [c.id]: _, ...resto }) => resto);
    try {
      const vuelta = await restaurarClase(c.id);
      reemplazar(vuelta);
      setGuardadas((g) =>
        g.tipo === "listo"
          ? { tipo: "listo", clases: g.clases.filter((x) => x.id !== c.id) }
          : g,
      );
      if (vuelta.curso) abrir(vuelta.curso);
      setAnuncio(
        `Lección ${vuelta.numero} restaurada${estaRetirada(c) ? ", sin publicar" : ""}.`,
      );
      foco.current = idTituloDe(vuelta);
    } catch (e) {
      setFallos((f) => ({
        ...f,
        [c.id]: mensajeDe(e, "No se pudo restaurar. Inténtalo otra vez."),
      }));
    } finally {
      setRestaurando(null);
    }
  }

  function alternarGuardadas(si: boolean) {
    setVerGuardadas(si);
    if (si) {
      setGuardadas({ tipo: "cargando" });
      setPedirGuardadas((n) => n + 1);
    }
  }

  const sustitutas = useMemo(
    () =>
      new Map(
        (listo?.clases ?? [])
          .filter((c) => c.sustituye)
          .map((c) => [c.sustituye!, c]),
      ),
    [listo],
  );
  const porId = useMemo(
    () => new Map((listo?.clases ?? []).map((c) => [c.id, c])),
    [listo],
  );
  const total = listo?.clases.length ?? 0;
  const cursosConLecciones = grupos
    .flatMap((g) => g.cursos)
    .filter((c) => c.lecciones.length > 0).length;
  const atender = grupos
    .flatMap((g) => g.cursos)
    .reduce((n, c) => n + c.atender, 0);

  function curso(c: GrupoCurso) {
    const abierto = abiertos?.has(c.curso) ?? false;
    return (
      <details
        key={c.curso}
        className="card grb-curso"
        open={abierto}
        onToggle={(e) => alternarCurso(c.curso, e.currentTarget.open)}
      >
        <summary className="grb-curso-cab">
          <span className="grb-curso-t">{c.curso}</span>
          <span className="sec sm">
            {c.lecciones.length
              ? lecciones(c.lecciones.length)
              : "Sin lecciones"}
          </span>
          {c.atender > 0 && (
            <Chip texto={`${c.atender} por atender`} tono="atender" />
          )}
          {c.sinSkool > 0 && (
            <span className="sec sm">
              {c.sinSkool === c.lecciones.length ? 'Sin ligas de Skool' : `${c.sinSkool} sin liga de Skool`}
            </span>
          )}
        </summary>
        {/* siempre montado (details lo oculta): cerrar el curso no corta una subida en curso */}
        <div className="grb-curso-cuerpo">
          {c.lecciones.length === 0 ? (
            <p className="sm sec">Todavía no hay lecciones en este curso.</p>
          ) : (
            <ul className="cls-lista" aria-label={`Lecciones de ${c.curso}`}>
              {c.lecciones.map((x) => (
                <li key={x.id}>
                  <TarjetaLeccion
                    clase={x}
                    limites={listo!.limites}
                    alClase={reemplazar}
                    alRecargar={recargar}
                    alQuitada={quitada}
                    alSustituta={nueva}
                    alAnuncio={setAnuncio}
                    archivoInicial={pendientes[x.id] ?? null}
                    alArchivoTomado={() =>
                      setPendientes(({ [x.id]: _, ...resto }) => resto)
                    }
                    sustituta={sustitutas.get(x.id) ?? null}
                    sustituida={
                      x.sustituye ? (porId.get(x.sustituye) ?? null) : null
                    }
                  />
                </li>
              ))}
            </ul>
          )}
          {!formulario && (
            <button
              type="button"
              className="btn ghost sm grb-aqui"
              onClick={() => setFormulario({ curso: c.curso })}
            >
              <Plus size={16} aria-hidden />
              Subir una lección a {c.curso}
            </button>
          )}
        </div>
      </details>
    );
  }

  return (
    <section aria-labelledby={ID_TITULO} className="grb">
      <h2 id={ID_TITULO} tabIndex={-1} className="cls-sr">
        Grabaciones
      </h2>
      <div className="adm-acciones">
        {listo && (
          <p className="sub grb-resumen">
            {total
              ? `${lecciones(total)} en ${cursosConLecciones === 1 ? "1 curso" : `${cursosConLecciones} cursos`}`
              : "Sin lecciones todavía"}
            {atender > 0 && ` · ${atender} esperan algo de ti`}
          </p>
        )}
        <span className="sp" />
        <label className="cls-check">
          <input
            type="checkbox"
            checked={verGuardadas}
            onChange={(e) => alternarGuardadas(e.target.checked)}
          />
          Ver retiradas
        </label>
        <Boton
          tam="sm"
          v="ghost"
          ico={RefreshCw}
          onClick={recargar}
          aria-busy={refrescando}
          disabled={!listo}
        >
          Actualizar
        </Boton>
        {listo && !formulario && (
          <Boton
            id={ID_SUBIR}
            tam="sm"
            v="primary"
            ico={Plus}
            onClick={() => setFormulario({})}
          >
            Subir grabación
          </Boton>
        )}
      </div>

      {carga.tipo === "cargando" && (
        <p className="sub" role="status">
          Leyendo…
        </p>
      )}
      {carga.tipo === "error" && (
        <div className="adm-vacio">
          <Err>{carga.mensaje}</Err>
          <Boton
            tam="sm"
            ico={RefreshCw}
            onClick={() => {
              setCarga({ tipo: "cargando" });
              setIntento((n) => n + 1);
            }}
          >
            Intentar otra vez
          </Boton>
        </div>
      )}

      {listo && (
        <div
          className={refrescando ? "adm-cargando" : undefined}
          aria-busy={refrescando}
        >
          {formulario && (
            <FormularioLeccion
              key={formulario.curso ?? "nueva"}
              limites={listo.limites}
              familias={listo.familias}
              clases={listo.clases}
              cursoInicial={formulario.curso}
              alCrear={alCrear}
              alCancelar={() => {
                foco.current = ID_SUBIR;
                setFormulario(null);
              }}
            />
          )}

          {grupos.length === 0 ? (
            <div className="card cls-vacio">
              <b>Todavía no hay cursos aquí</b>
              <p className="sm sec">
                Las lecciones que ya subiste viven en el catálogo del Aula
                (catalogo.json y loom.json). Aparecen aquí cuando se pasen a la
                tabla; desde ese momento también puedes subir lecciones nuevas a
                cualquier curso.
              </p>
            </div>
          ) : (
            grupos.map((g) => (
              <section
                key={g.familia ?? "—"}
                className="grb-familia"
                aria-label={g.familia ?? "Sin familia"}
              >
                <h3 className="eb">{g.familia ?? "Sin familia"}</h3>
                {g.cursos.map(curso)}
              </section>
            ))
          )}

          {verGuardadas && (
            <div className="cls-archivadas">
              <h3 className="eb">Retiradas y archivadas</h3>
              {guardadas.tipo === "cargando" && (
                <p role="status" className="sub">
                  Leyendo…
                </p>
              )}
              {guardadas.tipo === "error" && <Err>{guardadas.mensaje}</Err>}
              {guardadas.tipo === "listo" &&
                (guardadas.clases.length === 0 ? (
                  <p className="sub">
                    No hay lecciones retiradas ni archivadas.
                  </p>
                ) : (
                  <ul
                    className="cls-lista"
                    aria-label="Lecciones retiradas y archivadas"
                  >
                    {guardadas.clases.map((c) => (
                      <li key={c.id}>
                        <article
                          aria-labelledby={idTituloDe(c)}
                          className="card soft cls-carta"
                        >
                          <div className="cls-cab">
                            <h4
                              id={idTituloDe(c)}
                              tabIndex={-1}
                              className="cls-tit"
                            >
                              {c.curso} · {c.numero}. {c.titulo}
                            </h4>
                            <Chip
                              texto={estaRetirada(c) ? "Retirada" : "Archivada"}
                              tono="neutro"
                            />
                          </div>
                          {estaRetirada(c) && (
                            <p className="cls-linea">
                              Si la restauras vuelve sin publicar: hay que
                              procesarla otra vez.
                            </p>
                          )}
                          {fallos[c.id] && <Err>{fallos[c.id]}</Err>}
                          <div className="cls-acc">
                            <button
                              type="button"
                              className="btn secondary sm"
                              disabled={restaurando !== null}
                              aria-busy={restaurando === c.id}
                              onClick={() => void restaurar(c)}
                            >
                              {restaurando === c.id
                                ? "Restaurando…"
                                : "Restaurar"}
                            </button>
                          </div>
                        </article>
                      </li>
                    ))}
                  </ul>
                ))}
            </div>
          )}

          <Ayuda>
            Subir y medir un video no cuesta nada. Procesar sí: antes ves el
            monto y confirmas. El post nunca sale sin que lo apruebes.
          </Ayuda>
        </div>
      )}

      <details className="grb-sueltas">
        <summary className="grb-curso-cab">
          <span className="grb-curso-t">Clases sueltas</span>
          <span className="sec sm">Las que no son de un curso del Aula</span>
        </summary>
        <Clases />
      </details>

      <div
        role="status"
        aria-live="polite"
        aria-atomic="true"
        className="cls-sr"
      >
        {anuncio}
      </div>
    </section>
  );
}
