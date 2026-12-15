// Una lección del Aula en Grabaciones (OS·69.1): su lugar y título, el chip de estado y lo que toca hacer según cómo va:
//
//   borrador ─ subir el video (o se sube solo, si viene del alta)      subido ─ «Procesar…»: primero el COSTO, luego confirmar
//   procesando ─ los pasos del flujo                                   error ─ el paso que falló y «Reintentar…» (no repaga lo hecho)
//   en línea ─ resumen y liga de Loom (los escribió el flujo), el post por aprobar, «Sustituir video» y «Retirar…»
//
// · Nada que cueste corre sin que la persona vea el monto y confirme; nada público (el post) sale sin que lea el texto.
// · Retirar pide el título exacto (confirmación fuerte). Archivar (borrado suave) es solo para lo que no se publicó.
// · Todo lo del servidor se pinta como texto; las ligas solo se vuelven enlace si son https.
import {
  BookUp,
  BookX,
  Circle,
  Eraser,
  ExternalLink,
  EyeOff,
  Globe,
  MessageCircleQuestion,
  Mic,
  PenLine,
  Replace,
  ScrollText,
  Scissors,
  Send,
  Trash2,
  Upload,
  Video,
  VideoOff,
  type LucideIcon,
} from 'lucide-react';
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';

import { Ayuda, Barra, Err } from '../../components/ui';
import {
  aceptar,
  archivarClase,
  claveNueva,
  codigoDe,
  editarClase,
  esFalloAmbiguo,
  ligaSegura,
  lineaDelVideo,
  tieneVideo,
  urlDeVideo,
  type Clase,
  type LimitesClases,
} from '../../lib/admin/clases';
import {
  aprobarPost,
  cambiosEdicion,
  CAMPO_DEL_ERROR_EDICION,
  camposEdicion,
  costoDelError,
  dolares,
  enLinea,
  enLista,
  ensayarProceso,
  estadoLeccion,
  etiquetaEstadoPaso,
  etiquetaPartida,
  etiquetaPaso,
  faltaEnPost,
  faltaLigaSkool,
  fechaHora,
  ligaSkool,
  limitesGrabacion,
  lineaDelAula,
  lineaDeMovimiento,
  montoPartida,
  omitirPost,
  partirPost,
  pasoFallido,
  procesarLeccion,
  quienHizo,
  retirarLeccion,
  sustituirLeccion,
  tiempoDePaso,
  sustitutaDelError,
  textoPostConError,
  TITULO_POST_MAX,
  unirPost,
  validarEdicion,
  verLeccion,
  type CamposEdicion,
  type ErroresEdicion,
  type Costo,
  type Movimiento,
} from '../../lib/admin/grabaciones';
import { Campo, describe } from './FormularioClase';
import { ANUNCIO, Chip, idTituloDe, textoDeProgreso } from './TarjetaClase';
import { useSalvarFoco } from './useSalvarFoco';
import { useSubidaClase } from './useSubidaClase';

const BTN = 'btn secondary sm';

const mensaje = (e: unknown, respaldo: string) => (e instanceof Error && e.message ? e.message : respaldo);

const Linea = ({ children }: { children: ReactNode }) => <p className="cls-linea">{children}</p>;
/** Cierra con punto sin duplicarlo («… 7:00 a.m.» ya lo trae). */
const conPunto = (t: string) => (t.endsWith('.') ? t : `${t}.`);

export interface PropsTarjetaLeccion {
  clase: Clase;
  limites: LimitesClases;
  /** Una respuesta del servidor con la lección al día. */
  alClase: (c: Clase) => void;
  /** Volver a pedir la lista: una respuesta no dejó claro cómo quedó la lección. */
  alRecargar: () => void;
  /** La lección salió de la lista viva (archivada o retirada). */
  alQuitada: (c: Clase, anuncio: string) => void;
  /** La lección nueva que sustituirá a esta, con el video que ya se eligió. */
  alSustituta: (nueva: Clase, archivo: File) => void;
  alAnuncio: (texto: string) => void;
  /** El video que se eligió en el alta: la tarjeta lo sube al montarse, una vez. */
  archivoInicial?: File | null;
  alArchivoTomado?: () => void;
  /** La lección viva que está sustituyendo a esta, si hay. */
  sustituta?: Clase | null;
  /** La lección que esta sustituye, si sigue viva. */
  sustituida?: Clase | null;
}

export function TarjetaLeccion(p: PropsTarjetaLeccion) {
  const { clase, alClase, alRecargar } = p;
  const limites = limitesGrabacion(p.limites);
  const idEstado = useId();
  const s = useSubidaClase(clase, limites, alClase, alRecargar);
  const refTitulo = useRef<HTMLHeadingElement>(null);
  const guardarFoco = useSalvarFoco(refTitulo);
  const [abierto, setAbierto] = useState<'procesar' | 'editar' | 'retirar' | 'archivar' | 'historial' | null>(null);

  // el video del alta se sube solo, una vez
  const tomado = useRef(false);
  useEffect(() => {
    if (tomado.current || !p.archivoInicial || clase.estado !== 'borrador') return;
    tomado.current = true;
    void s.subir(p.archivoInicial);
    p.alArchivoTomado?.();
    // solo al montarse con el archivo
  }, [p.archivoInicial]);

  const e = estadoLeccion(clase);
  const subiendo = s.progreso !== null;
  const hayVideo = tieneVideo(clase);
  const sinMedir = hayVideo && clase.duracion_s == null && clase.estado === 'subido';
  const puedeSubir = clase.estado === 'borrador' && !subiendo;
  const subidaVieja = clase.estado === 'subiendo' && !subiendo && !s.sinConfirmar;
  const subidaAbierta = subidaVieja || (s.sinConfirmar && !subiendo);
  const puedeProcesar = !subiendo && Boolean(clase.duracion_s) && (clase.estado === 'subido' || clase.estado === 'error');
  const publicada = enLinea(clase);
  const archivable = !clase.publicada && clase.estado !== 'procesando' && !subiendo;
  const enlaceLoom = ligaSegura(clase.loom?.url ?? null);
  const enlaceSkool = ligaSkool(clase);
  const aula = lineaDelAula(clase);
  const editable = !subiendo && clase.estado !== 'procesando';
  const falla = pasoFallido(clase);
  const linea = lineaDelVideo(clase);
  const nombre = `la lección ${clase.numero}`;

  const alternar = (que: NonNullable<typeof abierto>) => setAbierto((a) => (a === que ? null : que));

  return (
    <article aria-labelledby={idTituloDe(clase)} className="card cls-carta grb-carta">
      <div className="cls-cab">
        <h3 ref={refTitulo} id={idTituloDe(clase)} tabIndex={-1} className="cls-tit">
          <span className="grb-lugar">{clase.numero}</span> {clase.titulo}
        </h3>
        <Chip texto={subiendo ? 'Subiendo' : e.texto} tono={subiendo ? 'subiendo' : e.tono} />
      </div>

      {p.sustituida && <Linea>Sustituye a «{p.sustituida.titulo}», que sigue en línea hasta que esta termine de procesarse.</Linea>}
      {p.sustituta && <Linea>Se está sustituyendo por «{p.sustituta.titulo}». Sigue en línea hasta el cambio.</Linea>}
      {clase.resumen && clase.estado === 'lista' && (
        <p className="cls-resumen">
          <span className="sec">Resumen: </span>
          {clase.resumen}
        </p>
      )}
      {(enlaceLoom || enlaceSkool) && (
        <div className="grb-ligas">
          {enlaceLoom && (
            <a className="cls-enlace" href={enlaceLoom} target="_blank" rel="noopener noreferrer">
              Ver en Loom
              <ExternalLink size={14} aria-hidden />
            </a>
          )}
          {enlaceSkool && (
            <a className="cls-enlace" href={enlaceSkool} target="_blank" rel="noopener noreferrer">
              Ver en Skool
              <ExternalLink size={14} aria-hidden />
            </a>
          )}
        </div>
      )}
      {faltaLigaSkool(clase) && <Linea>Falta la liga de Skool: pégala con «Editar».</Linea>}
      {aula && <Linea>{aula}</Linea>}
      <p role="status" className={linea ? 'cls-video-linea' : 'cls-sr'}>
        {linea}
      </p>
      {clase.estado === 'error' && (
        <Err>
          Falló{falla ? ` en «${etiquetaPaso(falla.paso)}»` : ''}: {falla?.error ?? clase.error ?? 'sin detalle.'}
        </Err>
      )}

      {clase.operacion && (clase.estado === 'procesando' || clase.estado === 'error') && <Pasos clase={clase} />}

      {s.progreso && (
        <div className="cls-progreso">
          <p id={idEstado} className="sm">
            {textoDeProgreso(s.progreso)}
          </p>
          {s.progreso.fase === 'subiendo' && <Barra valor={s.progreso.pct} max={100} etiqueta={`Subiendo el video de ${nombre}`} />}
          {s.puedeCancelar && (
            <button ref={guardarFoco} type="button" className={BTN} onClick={s.cancelar}>
              Cancelar
            </button>
          )}
        </div>
      )}
      <p role="status" className="cls-sr">
        {s.progreso ? ANUNCIO[s.progreso.fase] : ''}
      </p>
      {subidaVieja && <Ayuda>Hay una subida que quedó a medias. Si el video ya terminó de subir, confirma que llegó; si no, cancélala.</Ayuda>}
      {s.nota && (s.nota.tipo === 'error' ? <Err>{s.nota.texto}</Err> : <Ayuda>{s.nota.texto}</Ayuda>)}

      {clase.post && clase.estado === 'lista' && (
        <PostDeLeccion key={`${clase.id}-${clase.post.estado}`} clase={clase} alClase={alClase} alRecargar={alRecargar} alAnuncio={p.alAnuncio} />
      )}

      {!subiendo && (
        <div className="cls-acc">
          {puedeSubir && (
            <label className="btn secondary sm cls-subir">
              <input
                ref={guardarFoco}
                type="file"
                accept={aceptar(limites)}
                className="cls-sr"
                aria-label={`Subir video de ${nombre}`}
                onChange={(ev) => {
                  const a = ev.target.files?.[0];
                  ev.target.value = '';
                  if (a) void s.subir(a);
                }}
              />
              <Upload size={16} aria-hidden />
              Subir video
            </label>
          )}
          {subidaAbierta && (
            <button ref={guardarFoco} type="button" className={BTN} onClick={() => void s.reintentarConfirmacion()}>
              Reintentar la confirmación
            </button>
          )}
          {subidaAbierta && (
            <button ref={guardarFoco} type="button" className={BTN} onClick={() => void s.soltarSubidaVieja()}>
              Cancelar subida
            </button>
          )}
          {sinMedir && (
            <button ref={guardarFoco} type="button" className={BTN} onClick={() => void s.medirOtraVez()}>
              Medir duración
            </button>
          )}
          {puedeProcesar && (
            <button type="button" className={BTN} aria-expanded={abierto === 'procesar'} onClick={() => alternar('procesar')}>
              {clase.estado === 'error' ? 'Reintentar…' : 'Procesar…'}
            </button>
          )}
          {hayVideo && <VerVideo clase={clase} />}
          {publicada && !p.sustituta && <Sustituir clase={clase} limites={limites} alSustituta={p.alSustituta} alAnuncio={p.alAnuncio} />}
          {publicada && (
            <button type="button" className="btn ghost sm" aria-expanded={abierto === 'retirar'} onClick={() => alternar('retirar')}>
              Retirar…
            </button>
          )}
          {editable && (
            <button type="button" className="btn ghost sm" aria-expanded={abierto === 'editar'} onClick={() => alternar('editar')}>
              Editar
            </button>
          )}
          {archivable && (
            <button type="button" className="btn ghost sm" aria-expanded={abierto === 'archivar'} onClick={() => alternar('archivar')}>
              Archivar
            </button>
          )}
          {clase.estado !== 'borrador' && (
            <button type="button" className="btn ghost sm" aria-expanded={abierto === 'historial'} onClick={() => alternar('historial')}>
              Historial
            </button>
          )}
        </div>
      )}

      {abierto === 'procesar' && puedeProcesar && (
        <Procesar
          clase={clase}
          alHecho={(c) => {
            alClase(c);
            setAbierto(null);
            p.alAnuncio(`La lección ${c.numero} se mandó a procesar.`);
            refTitulo.current?.focus();
          }}
          alCerrar={() => setAbierto(null)}
          alRecargar={alRecargar}
        />
      )}
      {abierto === 'editar' && editable && (
        <Editar
          clase={clase}
          limites={limites}
          alHecho={(c) => {
            alClase(c);
            setAbierto(null);
            p.alAnuncio(`Lección ${c.numero} guardada.`);
            refTitulo.current?.focus();
          }}
          alCerrar={() => setAbierto(null)}
        />
      )}
      {abierto === 'retirar' && publicada && (
        <Retirar
          clase={clase}
          alHecho={(c) => p.alQuitada(c, `La lección ${c.numero} se retiró: ya no sale en «Pregúntale a la clase».`)}
          alCerrar={() => setAbierto(null)}
        />
      )}
      {abierto === 'archivar' && archivable && (
        <Archivar
          clase={clase}
          alHecho={() => p.alQuitada(clase, `La lección ${clase.numero} se archivó. No se borró nada.`)}
          alCerrar={() => setAbierto(null)}
        />
      )}
      {abierto === 'historial' && <Historial clase={clase} />}
    </article>
  );
}

// ---------------------------------------------------------------------------

/** El ícono de cada paso. Uno que esta pantalla no conoce sale con un punto. */
const ICONOS: Record<string, LucideIcon> = {
  transcribir: Mic,
  trocear: Scissors,
  resumir: ScrollText,
  subir_rag: MessageCircleQuestion,
  subir_loom: Video,
  subir_aula: BookUp,
  publicar: Globe,
  redactar_post: PenLine,
  publicar_post: Send,
  cambio: Replace,
  retirar_loom: VideoOff,
  retirar_aula: BookX,
  borrar_post: Trash2,
  borrar_rag: Eraser,
  ocultar: EyeOff,
};

/**
 * Los pasos del flujo en una fila de íconos unidos por una línea; el color dice el estado (verde hecho, ámbar en curso, rojo
 * falló, gris pendiente). Al pasar el cursor sale «Transcribir · Hecho»; el lector de pantalla lee lo mismo como texto.
 */
function Pasos({ clase }: { clase: Clase }) {
  const op = clase.operacion!;
  return (
    <ol className="grb-pasos" aria-label={`Pasos del flujo de la lección ${clase.numero}`}>
      {op.pasos.map((x) => {
        const Icono = ICONOS[x.paso] ?? Circle;
        const tiempo = tiempoDePaso(x);
        const nombre = `${etiquetaPaso(x.paso)} · ${etiquetaEstadoPaso(x.estado)}${tiempo ? ` · ${tiempo}` : ''}`;
        return (
          <li key={x.paso} className={`grb-paso ${x.estado}`}>
            <span className="grb-paso-i" data-nombre={nombre} aria-hidden>
              <Icono size={16} strokeWidth={2} />
            </span>
            <span className="cls-sr">{nombre}</span>
          </li>
        );
      })}
    </ol>
  );
}

type Proceso =
  | { tipo: 'ensayando' }
  | { tipo: 'viendo'; costo: Costo; reintento: boolean; aviso?: string }
  | { tipo: 'enviando'; costo: Costo; reintento: boolean };

/** «Procesar…»: primero el ensayo (cuánto cuesta, sin cambiar nada) y solo con el sí de la persona, el proceso de verdad. */
function Procesar({ clase, alHecho, alCerrar, alRecargar }: { clase: Clase; alHecho: (c: Clase) => void; alCerrar: () => void; alRecargar: () => void }) {
  const [p, setP] = useState<Proceso>({ tipo: 'ensayando' });
  const [falla, setFalla] = useState<string | null>(null);
  const si = useRef<HTMLButtonElement>(null);
  const id = useId();

  useEffect(() => {
    let vivo = true;
    ensayarProceso(clase.id).then(
      (r) =>
        vivo &&
        setP({
          tipo: 'viendo',
          costo: r.costo,
          reintento: Boolean(r.reintento),
        }),
      (e: unknown) => vivo && setFalla(mensaje(e, 'No pudimos calcular el costo. Inténtalo otra vez.')),
    );
    return () => {
      vivo = false;
    };
  }, [clase.id]);

  const viendo = p.tipo === 'viendo';
  useEffect(() => {
    if (viendo) si.current?.focus();
  }, [viendo]);

  async function confirmar() {
    if (p.tipo !== 'viendo') return;
    const { costo, reintento } = p;
    setP({ tipo: 'enviando', costo, reintento });
    setFalla(null);
    try {
      alHecho(await procesarLeccion(clase.id, costo.estimado_usd));
    } catch (e) {
      const nuevo = costoDelError(e);
      if (nuevo) {
        setP({
          tipo: 'viendo',
          costo: nuevo,
          reintento,
          aviso: 'El costo cambió desde que lo viste. Revísalo y confirma otra vez.',
        });
        return;
      }
      if (esFalloAmbiguo(e)) alRecargar();
      setP({ tipo: 'viendo', costo, reintento });
      setFalla(mensaje(e, 'No se pudo mandar a procesar. Inténtalo otra vez.'));
    }
  }

  return (
    <div className="grb-panel" role="group" aria-labelledby={`${id}-t`}>
      {p.tipo === 'ensayando' && !falla && (
        <p id={`${id}-t`} className="sm" role="status">
          Calculando cuánto cuesta…
        </p>
      )}
      {p.tipo !== 'ensayando' && (
        <>
          <b id={`${id}-t`}>
            {p.reintento ? 'Reintentar' : 'Procesar'} «{clase.titulo}» cuesta {dolares(p.costo.estimado_usd)}
          </b>
          {p.reintento && <p className="sm sec">Sigue desde el paso que falló: lo que ya se hizo no se vuelve a pagar.</p>}
          {p.tipo === 'viendo' && p.aviso && <Err>{p.aviso}</Err>}
          <ul className="grb-partidas">
            {p.costo.partidas.map((x) => (
              <li key={x.concepto}>
                <span>{etiquetaPartida(x.concepto)}</span>
                <span className={x.usd === null ? 'sec' : undefined}>{montoPartida(x)}</span>
              </li>
            ))}
          </ul>
          {p.costo.sin_precio.length > 0 && <p className="sm sec">El total no incluye lo que no tiene precio confirmado: {enLista(p.costo.sin_precio)}.</p>}
          {!p.reintento && (
            <p className="sm sec">
              Al confirmar se transcribe, se resume, se sube a «Pregúntale a la clase», a Loom y al Aula de Skool, y se publica la lección. El post espera tu aprobación.
            </p>
          )}
        </>
      )}
      {falla && <Err>{falla}</Err>}
      <div className="cls-acc">
        {p.tipo !== 'ensayando' && (
          <button
            ref={si}
            type="button"
            className="btn primary sm"
            disabled={p.tipo === 'enviando'}
            aria-busy={p.tipo === 'enviando'}
            onClick={() => void confirmar()}
          >
            {p.tipo === 'enviando' ? 'Mandando…' : `${p.reintento ? 'Reintentar' : 'Procesar'} por ${dolares(p.costo.estimado_usd)}`}
          </button>
        )}
        <button type="button" className="btn ghost sm" disabled={p.tipo === 'enviando'} onClick={alCerrar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

/** El post que redactó el flujo: se lee, se puede corregir y se aprueba (lo publica StickyHive) u omite. */
function PostDeLeccion({
  clase,
  alClase,
  alRecargar,
  alAnuncio,
}: {
  clase: Clase;
  alClase: (c: Clase) => void;
  alRecargar: () => void;
  alAnuncio: (t: string) => void;
}) {
  const post = clase.post!;
  const [partes, setPartes] = useState(() => partirPost(post.texto ?? ''));
  const [conLiga, setConLiga] = useState(true);
  const [enviando, setEnviando] = useState<'aprobar' | 'omitir' | null>(null);
  const [falla, setFalla] = useState<string | null>(null);
  const id = useId();
  const liga = ligaSegura(post.liga);

  async function mandar(que: 'aprobar' | 'omitir') {
    if (enviando) return;
    const falta = que === 'aprobar' ? faltaEnPost(partes, conLiga) : null;
    if (falta) {
      setFalla(falta);
      return;
    }
    setEnviando(que);
    setFalla(null);
    try {
      const c = que === 'aprobar' ? await aprobarPost(clase.id, unirPost(partes, conLiga)) : await omitirPost(clase.id);
      alClase(c);
      alAnuncio(que === 'aprobar' ? `El post de la lección ${c.numero} se está publicando.` : `La lección ${c.numero} queda sin post.`);
    } catch (e) {
      if (esFalloAmbiguo(e)) alRecargar();
      setFalla(mensaje(e, 'No se pudo. Inténtalo otra vez.'));
    } finally {
      setEnviando(null);
    }
  }

  if (post.estado === 'por_aprobar') {
    const ligaVideo = ligaSegura(partes.liga);
    return (
      <div className="grb-panel grb-post" role="group" aria-labelledby={`${id}-t`} aria-describedby={`${id}-a`}>
        <p id={`${id}-t`} className="lbl">
          El post, listo para revisar
        </p>
        <label htmlFor={`${id}-ti`} className="sm sec">
          Título
        </label>
        <input
          id={`${id}-ti`}
          className="in cls-in"
          value={partes.titulo}
          maxLength={TITULO_POST_MAX}
          autoComplete="off"
          onChange={(e) => setPartes({ ...partes, titulo: e.target.value })}
        />
        <label htmlFor={`${id}-ta`} className="sm sec">
          Texto
        </label>
        <textarea
          id={`${id}-ta`}
          className="cls-ta grb-post-ta"
          rows={6}
          value={partes.cuerpo}
          onChange={(e) => setPartes({ ...partes, cuerpo: e.target.value })}
        />
        {partes.liga && (
          <div className="grb-post-liga">
            <span className="sm sec">Liga del video</span>
            {ligaVideo ? (
              <a className="cls-enlace" href={ligaVideo} target="_blank" rel="noopener noreferrer">
                {ligaVideo}
                <ExternalLink size={14} aria-hidden />
              </a>
            ) : (
              <span className="sm">{partes.liga}</span>
            )}
            <label className="sm">
              <input type="checkbox" checked={conLiga} onChange={(e) => setConLiga(e.target.checked)} /> Incluir la liga: Skool muestra el video en el post
            </label>
          </div>
        )}
        <p id={`${id}-a`} className="sm sec">
          Se publica tal como lo ves aquí: el título arriba, luego el texto{partes.liga && conLiga ? ' y al final la liga del video' : ''}. Corrígelo si hace falta.
        </p>
        {falla && <Err>{falla}</Err>}
        <div className="cls-acc">
          <button
            type="button"
            className="btn primary sm"
            disabled={enviando !== null}
            aria-busy={enviando === 'aprobar'}
            onClick={() => void mandar('aprobar')}
          >
            {enviando === 'aprobar' ? 'Publicando…' : 'Aprobar y publicar'}
          </button>
          <button type="button" className="btn ghost sm" disabled={enviando !== null} aria-busy={enviando === 'omitir'} onClick={() => void mandar('omitir')}>
            No publicar post
          </button>
        </div>
      </div>
    );
  }
  if (post.estado === 'publicando') return <Linea>El post se está publicando.</Linea>;
  // las importadas del catálogo ya existían: su «omitido» no es una decisión de nadie y no se dice nada
  if (post.estado === 'omitido') return clase.origen === 'liga' ? null : <Linea>Sin post: se decidió no publicarlo.</Linea>;
  if (post.estado === 'error') return <Err>{textoPostConError(clase)}</Err>;
  if (post.estado === 'publicado')
    return liga ? (
      <a className="cls-enlace" href={liga} target="_blank" rel="noopener noreferrer">
        Ver el post
        <ExternalLink size={14} aria-hidden />
      </a>
    ) : (
      // StickyHive no siempre da la liga: el post sí salió
      <Linea>{conPunto(`Post publicado en Skool${post.publicado_en ? ` el ${fechaHora(post.publicado_en)}` : ''}`)}</Linea>
    );
  return null;
}

/** «Sustituir video»: se elige el video nuevo y se crea la lección que tomará su lugar (mismo curso y lugar). */
function Sustituir({
  clase,
  limites,
  alSustituta,
  alAnuncio,
}: {
  clase: Clase;
  limites: LimitesClases;
  alSustituta: (c: Clase, a: File) => void;
  alAnuncio: (t: string) => void;
}) {
  const [clave] = useState(claveNueva);
  const [enviando, setEnviando] = useState(false);
  const [falla, setFalla] = useState<string | null>(null);

  async function elegir(a: File) {
    if (enviando) return;
    setEnviando(true);
    setFalla(null);
    try {
      const nueva = await sustituirLeccion(clase.id, clave);
      alSustituta(nueva, a);
      alAnuncio(`Se creó la lección que sustituirá a la ${clase.numero}. Su video se está subiendo.`);
    } catch (e) {
      setFalla(sustitutaDelError(e) ? 'Ya hay una lección nueva sustituyendo a esta. Actualiza la lista.' : mensaje(e, 'No se pudo empezar a sustituirla.'));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <>
      <label className={`btn secondary sm cls-subir${enviando ? ' is-busy' : ''}`} aria-busy={enviando}>
        <input
          type="file"
          accept={aceptar(limites)}
          className="cls-sr"
          disabled={enviando}
          aria-label={`Sustituir el video de la lección ${clase.numero}`}
          onChange={(ev) => {
            const a = ev.target.files?.[0];
            ev.target.value = '';
            if (a) void elegir(a);
          }}
        />
        <Upload size={16} aria-hidden />
        {enviando ? 'Creando…' : 'Sustituir video'}
      </label>
      {falla && <Err>{falla}</Err>}
    </>
  );
}

const comparable = (t: string) => t.normalize('NFC').split(/\s+/).filter(Boolean).join(' ').toLocaleLowerCase('es');

/** Retirar: confirmación fuerte con el título exacto. */
function Retirar({ clase, alHecho, alCerrar }: { clase: Clase; alHecho: (c: Clase) => void; alCerrar: () => void }) {
  const [escrito, setEscrito] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [falla, setFalla] = useState<string | null>(null);
  const campo = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => {
    campo.current?.focus();
  }, []);
  const coincide = comparable(escrito) === comparable(clase.titulo);

  async function retirar() {
    if (!coincide || enviando) return;
    setEnviando(true);
    setFalla(null);
    try {
      alHecho(await retirarLeccion(clase.id, escrito));
    } catch (e) {
      setFalla(mensaje(e, 'No se pudo retirar. Inténtalo otra vez.'));
      setEnviando(false);
    }
  }

  return (
    <div className="grb-panel cls-confirma" role="alertdialog" aria-labelledby={`${id}-t`} aria-describedby={`${id}-d`}>
      <b id={`${id}-t`}>¿Retirar la lección {clase.numero}?</b>
      <p id={`${id}-d`} className="sm sec">
        Sale de «Pregúntale a la clase» al momento. Después se borra su post y en Loom queda privada, en la carpeta «Retiradas». La transcripción y el resumen
        se guardan.
      </p>
      <label className="lbl" htmlFor={`${id}-in`}>
        Para confirmar, escribe su título: «{clase.titulo}»
      </label>
      <input ref={campo} id={`${id}-in`} className="in cls-in" value={escrito} autoComplete="off" onChange={(e) => setEscrito(e.target.value)} />
      {falla && <Err>{falla}</Err>}
      <div className="cls-acc">
        <button type="button" className="btn inverse sm" disabled={!coincide || enviando} aria-busy={enviando} onClick={() => void retirar()}>
          {enviando ? 'Retirando…' : 'Retirar la lección'}
        </button>
        <button type="button" className="btn ghost sm" disabled={enviando} onClick={alCerrar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

/** Editar: título, lugar en el curso y, en las importadas del catálogo, la liga de Skool. Solo se manda lo que cambió. */
function Editar({ clase, limites, alHecho, alCerrar }: { clase: Clase; limites: LimitesClases; alHecho: (c: Clase) => void; alCerrar: () => void }) {
  const [c, setC] = useState<CamposEdicion>(() => camposEdicion(clase));
  const [errores, setErrores] = useState<ErroresEdicion>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const id = useId();
  const primero = useRef<HTMLInputElement>(null);
  useEffect(() => {
    primero.current?.focus();
  }, []);
  const conLiga = clase.origen === 'liga';

  function poner(k: keyof CamposEdicion, v: string) {
    setC((x) => ({ ...x, [k]: v }));
    setErrores(({ [k]: _, ...resto }) => resto);
    setGeneral(null);
  }

  async function guardar(ev: FormEvent) {
    ev.preventDefault();
    if (enviando) return;
    const e = validarEdicion(c, limites);
    if (Object.keys(e).length) return setErrores(e);
    const cambios = cambiosEdicion(clase, c);
    if (Object.keys(cambios).length === 0) return alCerrar();
    setEnviando(true);
    try {
      alHecho(await editarClase(clase.id, cambios));
    } catch (err) {
      const codigo = codigoDe(err);
      const campo = codigo ? CAMPO_DEL_ERROR_EDICION[codigo] : undefined;
      const texto = mensaje(err, 'No se pudo guardar. Inténtalo otra vez.');
      if (campo) setErrores({ [campo]: texto });
      else setGeneral(texto);
      setEnviando(false);
    }
  }

  const f = (k: string) => `${id}-${k}`;
  return (
    <form className="grb-panel" aria-label={`Editar la lección ${clase.numero}`} onSubmit={(e) => void guardar(e)} noValidate>
      <div className="cls-form-fila">
        <Campo id={f('lugar')} etiqueta="Lugar en el curso" error={errores.lugar}>
          <input
            ref={primero}
            id={f('lugar')}
            className="in cls-in"
            value={c.lugar}
            inputMode="numeric"
            autoComplete="off"
            {...describe(f('lugar'), errores.lugar, false)}
            onChange={(e) => poner('lugar', e.target.value)}
          />
        </Campo>
        <Campo id={f('titulo')} etiqueta="Título" error={errores.titulo}>
          <input
            id={f('titulo')}
            className="in cls-in"
            value={c.titulo}
            maxLength={limites.titulo_max}
            autoComplete="off"
            {...describe(f('titulo'), errores.titulo, false)}
            onChange={(e) => poner('titulo', e.target.value)}
          />
        </Campo>
      </div>
      {conLiga && (
        <Campo
          id={f('liga')}
          etiqueta="Liga de la lección en Skool"
          ayuda="La de la página de la lección, por ejemplo https://www.skool.com/…"
          error={errores.liga}
        >
          <input
            id={f('liga')}
            className="in cls-in"
            value={c.liga}
            inputMode="url"
            autoComplete="off"
            {...(limites.liga_max ? { maxLength: limites.liga_max } : {})}
            {...describe(f('liga'), errores.liga, true)}
            onChange={(e) => poner('liga', e.target.value)}
          />
        </Campo>
      )}
      {general && <Err>{general}</Err>}
      <div className="cls-acc">
        <button type="submit" className="btn primary sm" disabled={enviando} aria-busy={enviando}>
          {enviando ? 'Guardando…' : 'Guardar'}
        </button>
        <button type="button" className="btn ghost sm" disabled={enviando} onClick={alCerrar}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

function Archivar({ clase, alHecho, alCerrar }: { clase: Clase; alHecho: () => void; alCerrar: () => void }) {
  const [enviando, setEnviando] = useState(false);
  const [falla, setFalla] = useState<string | null>(null);
  const si = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    si.current?.focus();
  }, []);

  async function archivar() {
    if (enviando) return;
    setEnviando(true);
    setFalla(null);
    try {
      await archivarClase(clase.id);
      alHecho();
    } catch (e) {
      setFalla(mensaje(e, 'No se pudo archivar. Inténtalo otra vez.'));
      setEnviando(false);
    }
  }

  return (
    <div className="grb-panel cls-confirma" role="alertdialog" aria-labelledby={`${id}-t`} aria-describedby={`${id}-d`}>
      <b id={`${id}-t`}>¿Archivar la lección {clase.numero}?</b>
      <p id={`${id}-d`} className="sm sec">
        Deja de aparecer en el curso y suelta su lugar. No se borra nada y se puede restaurar.
      </p>
      {falla && <Err>{falla}</Err>}
      <div className="cls-acc">
        <button ref={si} type="button" className="btn inverse sm" disabled={enviando} aria-busy={enviando} onClick={() => void archivar()}>
          {enviando ? 'Archivando…' : 'Archivar'}
        </button>
        <button type="button" className="btn ghost sm" disabled={enviando} onClick={alCerrar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

type Hist = { tipo: 'cargando' } | { tipo: 'error'; texto: string } | { tipo: 'listo'; filas: Movimiento[] };

function Historial({ clase }: { clase: Clase }) {
  const [h, setH] = useState<Hist>({ tipo: 'cargando' });
  useEffect(() => {
    const c = new AbortController();
    verLeccion(clase.id, c.signal).then(
      (r) => setH({ tipo: 'listo', filas: r.historial }),
      (e: unknown) => {
        if (!(e instanceof DOMException && e.name === 'AbortError'))
          setH({
            tipo: 'error',
            texto: mensaje(e, 'No pudimos leer el historial.'),
          });
      },
    );
    return () => c.abort();
  }, [clase.id, clase.actualizado]);

  return (
    <div className="grb-panel">
      <b className="sm">Historial</b>
      {h.tipo === 'cargando' && (
        <p className="sm sec" role="status">
          Leyendo…
        </p>
      )}
      {h.tipo === 'error' && <Err>{h.texto}</Err>}
      {h.tipo === 'listo' &&
        (h.filas.length === 0 ? (
          <p className="sm sec">Todavía no hay movimientos.</p>
        ) : (
          <ul className="grb-hist">
            {h.filas.map((m, i) => (
              <li key={`${m.en ?? ''}-${i}`}>
                <span className="sec">{fechaHora(m.en)}</span> · {lineaDeMovimiento(m)}
                {quienHizo(m) && ` · ${quienHizo(m)}`}
              </li>
            ))}
          </ul>
        ))}
    </div>
  );
}

type Video = { tipo: 'cerrado' } | { tipo: 'pidiendo' } | { tipo: 'listo'; url: string } | { tipo: 'fallo'; texto: string };

/** La vista previa (URL firmada de 2 h): se usa en el <video> y no se enseña ni se guarda. */
function VerVideo({ clase }: { clase: Clase }) {
  const [v, setV] = useState<Video>({ tipo: 'cerrado' });
  const reproductor = useRef<HTMLVideoElement>(null);
  const listo = v.tipo === 'listo';
  useEffect(() => {
    if (listo) reproductor.current?.focus();
  }, [listo]);

  async function alternar() {
    if (v.tipo === 'listo') return setV({ tipo: 'cerrado' });
    if (v.tipo === 'pidiendo') return;
    setV({ tipo: 'pidiendo' });
    try {
      setV({ tipo: 'listo', url: (await urlDeVideo(clase.id)).url });
    } catch (e) {
      setV({ tipo: 'fallo', texto: mensaje(e, 'No pudimos abrir el video.') });
    }
  }

  return (
    <>
      <button type="button" className={BTN} disabled={v.tipo === 'pidiendo'} aria-busy={v.tipo === 'pidiendo'} onClick={() => void alternar()}>
        {v.tipo === 'pidiendo' ? 'Abriendo…' : v.tipo === 'listo' ? 'Ocultar video' : 'Ver video'}
      </button>
      {v.tipo === 'fallo' && <Err>{v.texto}</Err>}
      {v.tipo === 'listo' && (
        <video
          ref={reproductor}
          src={v.url}
          controls
          playsInline
          preload="metadata"
          aria-label={`Vista previa de la lección ${clase.numero}`}
          className="cls-video grb-video"
          onError={() =>
            setV({
              tipo: 'fallo',
              texto: 'No pudimos cargar el video. Pulsa «Ver video» otra vez.',
            })
          }
        >
          <track kind="captions" />
        </video>
      )}
    </>
  );
}
