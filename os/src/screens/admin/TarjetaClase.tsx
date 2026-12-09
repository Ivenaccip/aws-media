// Una clase en la lista: número y título, el chip de estado, lo que se sabe del video y sus acciones (subir el video, ver la
// vista previa, editar, archivar). La archivada es otra tarjeta, más chica, con «Restaurar».
//
// Todo lo que viene del servidor (título, resumen, nombre del archivo, error, liga) se pinta como TEXTO. La liga solo se vuelve
// enlace si es https; la URL firmada del video se usa para el <video> y no se enseña ni se guarda.
import { ExternalLink, Upload } from 'lucide-react';
import { useEffect, useId, useRef, useState, type ReactNode, type Ref } from 'react';

import { Ayuda, Barra, Err } from '../../components/ui';
import {
  aceptar,
  etiquetaEstado,
  fechaLarga,
  ligaSegura,
  lineaDelVideo,
  tieneVideo,
  tonoEstado,
  urlDeVideo,
  type Clase,
  type LimitesClases,
  type TonoEstado,
} from '../../lib/admin/clases';
import { useSalvarFoco } from './useSalvarFoco';
import { useSubidaClase, type Progreso } from './useSubidaClase';

export function Chip({ texto, tono }: { texto: string; tono: TonoEstado | 'atender' }) {
  return <span className={`bdg sm cls-chip ${tono}`}>{texto}</span>;
}

export const idTituloDe = (c: Clase) => `clase-${c.id}-titulo`;
export const idEditarDe = (c: Clase) => `clase-${c.id}-editar`;
export const idArchivarDe = (c: Clase) => `clase-${c.id}-archivar`;

function Encabezado({ clase, chip, refTitulo }: { clase: Clase; chip: ReactNode; refTitulo?: Ref<HTMLHeadingElement> }) {
  return (
    <div className="cls-cab">
      <h3 ref={refTitulo} id={idTituloDe(clase)} tabIndex={-1} className="cls-tit">
        Clase {clase.numero} · {clase.titulo}
      </h3>
      {chip}
    </div>
  );
}

const Linea = ({ children }: { children: ReactNode }) => <p className="cls-linea">{children}</p>;

function Datos({ clase }: { clase: Clase }) {
  const fecha = fechaLarga(clase.grabada_en);
  const enlace = ligaSegura(clase.liga);
  return (
    <>
      {fecha && <Linea>Grabada el {fecha}</Linea>}
      {clase.resumen && (
        <p className="cls-resumen">
          <span className="sec">Para qué sirve: </span>
          {clase.resumen}
        </p>
      )}
      {clase.liga &&
        (enlace ? (
          <a className="cls-enlace" href={enlace} target="_blank" rel="noopener noreferrer">
            Abrir la liga de referencia
            <ExternalLink size={14} aria-hidden />
          </a>
        ) : (
          // una liga que no es https no se vuelve enlace: se lee como texto
          <Linea>Liga de referencia: {clase.liga}</Linea>
        ))}
    </>
  );
}

export const textoDeProgreso = (p: Progreso) =>
  p.fase === 'permiso'
    ? 'Pidiendo permiso de subida…'
    : p.fase === 'subiendo'
      ? `Subiendo… ${p.pct} %`
      : p.fase === 'confirmando'
        ? 'Confirmando que el video llegó…'
        : 'Midiendo cuánto dura el video…';

// lo que el lector de pantalla oye al cambiar de fase (el porcentaje no se anuncia: cambiaría a cada rato)
export const ANUNCIO: Record<Progreso['fase'], string> = {
  permiso: 'Pidiendo permiso de subida.',
  subiendo: 'Subiendo el video.',
  confirmando: 'Confirmando que el video llegó.',
  midiendo: 'Midiendo cuánto dura el video.',
};

type Video = { tipo: 'cerrado' } | { tipo: 'pidiendo' } | { tipo: 'listo'; url: string } | { tipo: 'fallo'; texto: string };

const TEXTO_VIDEO_ROTO = 'No pudimos cargar el video. Pulsa «Ver video» otra vez para pedir una liga nueva.';

const BTN = 'btn secondary sm';

export interface PropsTarjetaClase {
  clase: Clase;
  limites: LimitesClases;
  /** Una respuesta del servidor con la clase al día. */
  alClase: (c: Clase) => void;
  /** Volver a pedir la lista: una respuesta no dejó claro cómo quedó la clase en el servidor. */
  alRecargar: () => void;
  alEditar: () => void;
  alArchivar: () => void;
  /** Por qué falló archivar esta clase: se lee AQUÍ, junto al botón que se pulsó. */
  aviso?: string | null;
  /** La confirmación de archivar, en la propia tarjeta (no un diálogo encima de todo). */
  confirmar?: ReactNode;
}

export function TarjetaClase({ clase, limites, alClase, alRecargar, alEditar, alArchivar, aviso, confirmar }: PropsTarjetaClase) {
  const idEstado = useId();
  const s = useSubidaClase(clase, limites, alClase, alRecargar);
  const [video, setVideo] = useState<Video>({ tipo: 'cerrado' });
  const pidiendoVideo = useRef(false);
  const reproductor = useRef<HTMLVideoElement>(null);
  // el título no se desmonta nunca: ahí cae el foco si el control que lo tenía desaparece porque la subida empezó o terminó
  const refTitulo = useRef<HTMLHeadingElement>(null);
  const guardarFoco = useSalvarFoco(refTitulo);

  const hayVideoListo = video.tipo === 'listo';
  useEffect(() => {
    if (hayVideoListo) reproductor.current?.focus();
  }, [hayVideoListo]);

  async function verVideo() {
    if (video.tipo === 'listo') {
      setVideo({ tipo: 'cerrado' });
      return;
    }
    if (pidiendoVideo.current) return;
    pidiendoVideo.current = true;
    setVideo({ tipo: 'pidiendo' });
    try {
      const r = await urlDeVideo(clase.id);
      setVideo({ tipo: 'listo', url: r.url });
    } catch (e) {
      setVideo({ tipo: 'fallo', texto: e instanceof Error ? e.message : String(e) });
    } finally {
      pidiendoVideo.current = false;
    }
  }

  const subiendo = s.progreso !== null;
  const hayVideo = tieneVideo(clase);
  const sinMedir = hayVideo && clase.duracion_s == null;
  const puedeSubir = clase.origen === 'archivo' && clase.estado === 'borrador' && !subiendo;
  // el servidor la tiene «subiendo» y aquí no hay ninguna en curso: quedó a medias (se cerró la pestaña, se cortó la red…)
  const subidaVieja = clase.estado === 'subiendo' && !subiendo && !s.sinConfirmar;
  const subidaAbierta = subidaVieja || (s.sinConfirmar && !subiendo);
  const linea = lineaDelVideo(clase);
  const n = clase.numero;

  return (
    <article aria-labelledby={idTituloDe(clase)} className="card cls-carta">
      <Encabezado
        clase={clase}
        refTitulo={refTitulo}
        chip={<Chip texto={subiendo ? 'Subiendo' : etiquetaEstado(clase)} tono={subiendo ? 'subiendo' : tonoEstado(clase.estado)} />}
      />
      <Datos clase={clase} />
      {clase.origen === 'liga' && <Linea>Es solo una referencia: no lleva video que subir.</Linea>}
      {clase.nombre_original && <Linea>Archivo: {clase.nombre_original}</Linea>}
      {/* siempre montado: al llenarse, el lector de pantalla lo anuncia */}
      <p role="status" className={linea ? 'cls-video-linea' : 'cls-sr'}>
        {linea}
      </p>
      {clase.error && <Err>Falló: {clase.error}</Err>}
      {subidaVieja && (
        <Ayuda>
          Hay una subida en curso o que quedó a medias. Si el video ya terminó de subir, confirma que llegó; si no avanza, cancélala
          para empezar de nuevo.
        </Ayuda>
      )}

      {s.progreso && (
        <div className="cls-progreso">
          <p id={idEstado} className="sm">
            {textoDeProgreso(s.progreso)}
          </p>
          {s.progreso.fase === 'subiendo' && <Barra valor={s.progreso.pct} max={100} etiqueta={`Subiendo el video de la clase ${n}`} />}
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

      {s.nota && (s.nota.tipo === 'error' ? <Err>{s.nota.texto}</Err> : <Ayuda>{s.nota.texto}</Ayuda>)}
      {aviso && <Err>{aviso}</Err>}

      {!subiendo && (
        <div className="cls-acc">
          {puedeSubir && (
            <label className="btn secondary sm cls-subir">
              <input
                ref={guardarFoco}
                type="file"
                accept={aceptar(limites)}
                className="cls-sr"
                aria-label={`Subir video de la clase ${n}`}
                onChange={(e) => {
                  const archivo = e.target.files?.[0];
                  e.target.value = ''; // elegir el mismo archivo otra vez vuelve a avisar
                  if (archivo) void s.subir(archivo);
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
            <button ref={guardarFoco} type="button" className={BTN} onClick={() => void s.medirOtraVez()} aria-label={`Medir duración de la clase ${n}`}>
              Medir duración
            </button>
          )}
          {hayVideo && (
            <button
              type="button"
              className={BTN}
              aria-label={`${video.tipo === 'listo' ? 'Ocultar' : 'Ver'} video de la clase ${n}`}
              disabled={video.tipo === 'pidiendo'}
              aria-busy={video.tipo === 'pidiendo'}
              onClick={() => void verVideo()}
            >
              {video.tipo === 'pidiendo' ? 'Abriendo…' : video.tipo === 'listo' ? 'Ocultar video' : 'Ver video'}
            </button>
          )}
          <button id={idEditarDe(clase)} type="button" className="btn ghost sm" aria-label={`Editar la clase ${n}`} onClick={alEditar}>
            Editar
          </button>
          <button id={idArchivarDe(clase)} type="button" className="btn ghost sm" aria-label={`Archivar la clase ${n}`} onClick={alArchivar}>
            Archivar
          </button>
        </div>
      )}
      {confirmar}

      {video.tipo === 'fallo' && <Err>{video.texto}</Err>}
      {video.tipo === 'listo' && (
        <video
          ref={reproductor}
          src={video.url}
          controls
          playsInline
          preload="metadata"
          aria-label={`Vista previa de la clase ${n}`}
          className="cls-video"
          onError={() => setVideo({ tipo: 'fallo', texto: TEXTO_VIDEO_ROTO })}
        >
          <track kind="captions" />
        </video>
      )}
    </article>
  );
}

export interface PropsTarjetaArchivada {
  clase: Clase;
  alRestaurar: () => void;
  /** Mientras se restaura, el botón dice «Restaurando…» y no acepta otro clic. */
  restaurando: boolean;
  aviso?: string | null;
}

export function TarjetaArchivada({ clase, alRestaurar, restaurando, aviso }: PropsTarjetaArchivada) {
  const linea = lineaDelVideo(clase);
  return (
    <article aria-labelledby={idTituloDe(clase)} className="card soft cls-carta">
      <Encabezado clase={clase} chip={<Chip texto="Archivada" tono="neutro" />} />
      <Datos clase={clase} />
      {linea && <Linea>{linea}</Linea>}
      {aviso && <Err>{aviso}</Err>}
      <div className="cls-acc">
        <button
          type="button"
          className={BTN}
          aria-label={`Restaurar la clase ${clase.numero}`}
          disabled={restaurando}
          aria-busy={restaurando}
          onClick={alRestaurar}
        >
          {restaurando ? 'Restaurando…' : 'Restaurar'}
        </button>
      </div>
    </article>
  );
}
