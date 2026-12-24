// La ventana «¿Cómo me llamo?» (votación del nombre de la llama, 24 dic 2026; diseño: artefacto
// «Propuestas para Inicio», Nombre y Gracias). Reglas (lib/llama.ts):
//   · sale UNA vez por persona, vote o no; solo en la ruta de Inicio y con el roadmap armado;
//   · solo si el GET dice abierta y no visto; al salir se marca «visto»; si el GET falla, no sale;
//   · va montada aquí y no dentro de <Inicio/>: el regalo (#/premio) y el recorrido (#/recorrido)
//     pintan Inicio por debajo y la ventana nunca debe salir encima de ellos.
// Lo que escribe la gente (su propuesta) se pinta como texto, nunca como HTML.
import { Award, Check } from 'lucide-react';
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';

import {
  cierreTxt, debeSalir, faltaParaVotar, guarda, INSIGNIA, leerLlama, marcaQueSalio, marcarVisto, MAX_NOMBRE,
  nombreDelVoto, OPCIONES, useLlama, votar, yaSalio, largo, type EstadoLlama, type Opcion, type Voto,
} from '../lib/llama';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';
import { Llama } from './Llama';
import { Boton, Err } from './ui';

/** Inicio con la ventana: mientras está abierta, lo de atrás queda inerte. */
export function ConVotoLlama({ children }: { children: ReactNode }) {
  const { e } = useOS();
  const [abierta, setAbierta] = useState<EstadoLlama | null>(null);
  return (
    <>
      <div inert={!!abierta}>{children}</div>
      {e.armado && !abierta && <Vigia abre={setAbierta} />}
      {abierta && <Ventana inicial={abierta} cierra={() => setAbierta(null)} />}
    </>
  );
}

/** Pide el estado (una vez por carga de página) y abre la ventana si toca. */
function Vigia({ abre }: { abre: (e: EstadoLlama) => void }) {
  const { e } = useOS();
  const v = useLlama();
  const estado = v.tipo === 'listo' ? v.estado : null;
  useEffect(() => {
    if (!debeSalir({ estado, armado: e.armado, yaSalio: yaSalio(), otraVentana: false }) || !estado) return;
    marcaQueSalio();
    abre(estado);
    // si «visto» no se guarda, en esta carga ya no vuelve a salir (marcaQueSalio)
    void marcarVisto().then((r) => {
      if (r.tipo === 'ok') guarda(r.estado);
    });
  }, [estado, e.armado, abre]);
  return null;
}

type Fallo = { codigo: string; texto: string };

const TXT: Record<string, string> = {
  votacion_cerrada: 'La votación ya cerró. Después te cuento cuál nombre ganó.',
  sin_cuenta: 'Para votar necesitas tu cuenta conectada. Inténtalo más tarde.',
  no_disponible: 'La votación no está disponible ahorita. Inténtalo en unos minutos.',
  voto_invalido: 'Ese nombre no se puede usar. Prueba con otro.',
};

function Ventana({ inicial, cierra }: { inicial: EstadoLlama; cierra: () => void }) {
  const { e } = useOS();
  const caja = useRef<HTMLDivElement>(null);
  const antes = useRef<Element | null>(null);
  // si ya había votado (otro equipo), se agradece de una vez
  const [voto, setVoto] = useState<Voto | null>(inicial.voto);
  const [previo, setPrevio] = useState(!!inicial.voto);
  const [insignia, setInsignia] = useState(inicial.insignia);
  const [cierraEl, setCierraEl] = useState(inicial.cierra);
  const [opcion, setOpcion] = useState<Opcion | null>(null);
  const [propio, setPropio] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [fallo, setFallo] = useState<Fallo | null>(null);
  const [cerrada, setCerrada] = useState(!inicial.abierta);
  const id = useId();

  useEffect(() => {
    antes.current = document.activeElement;
    caja.current?.focus();
    return () => {
      if (antes.current instanceof HTMLElement && antes.current.isConnected) antes.current.focus();
    };
  }, []);
  useEffect(() => {
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        cierra();
      }
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [cierra]);
  // al pasar a «gracias», el foco va al título nuevo
  useEffect(() => {
    if (voto) caja.current?.focus();
  }, [voto]);

  const toma = (x: EstadoLlama) => {
    guarda(x);
    setInsignia(x.insignia);
    setCierraEl(x.cierra);
    if (!x.abierta) setCerrada(true);
  };

  const envia = async (ev: FormEvent) => {
    ev.preventDefault();
    if (enviando || cerrada || faltaParaVotar(opcion, propio) || !opcion) return;
    setEnviando(true);
    setFallo(null);
    const r = await votar(opcion, propio);
    if (r.tipo === 'ok') {
      toma(r.estado);
      setVoto(r.estado.voto ?? { opcion, nombre: propio });
    } else if (r.tipo === 'error' && r.codigo === 'ya_votaste') {
      // ya había votado (en otra pestaña o en otro equipo): se agradece con el voto que quedó
      const x = r.estado ?? (await leerLlama().then((y) => (y.tipo === 'ok' ? y.estado : null)));
      if (x?.voto) {
        toma(x);
        setPrevio(true);
        setVoto(x.voto);
      } else {
        setFallo({ codigo: r.codigo, texto: r.texto || 'Ya habías votado.' });
      }
    } else if (r.tipo === 'error') {
      if (r.estado) toma(r.estado);
      if (r.codigo === 'votacion_cerrada') setCerrada(true);
      setFallo({ codigo: r.codigo, texto: r.texto || TXT[r.codigo] || 'No se pudo guardar tu voto. Inténtalo otra vez.' });
    }
    setEnviando(false);
  };

  if (voto) {
    const elegido = nombreDelVoto(voto);
    const dia = cierreTxt(cierraEl);
    return (
      <>
        <div className="vel todo" aria-hidden />
        <div className="pop vl" role="dialog" aria-modal="true" aria-labelledby={`${id}-g`} tabIndex={-1} ref={caja}>
          <div className="vl-l osc" aria-hidden>
            <Llama pose="celebra" alto={250} alt="" />
          </div>
          <div className="vl-c">
            <h2 className="vl-t" id={`${id}-g`}>¡Gracias, {pila(e)}!</h2>
            <p className="vl-d">
              {previo ? 'Ya habías votado por ' : 'Votaste por '}
              <b>{elegido}</b>. Me encanta que me ayudes a tener nombre.{' '}
              {dia ? `La votación cierra el ${dia} y después te cuento cuál ganó.` : 'Cuando cierre la votación te cuento cuál ganó.'}
            </p>
            {insignia && (
              <div className="vl-ins">
                <span className="vl-ins-i" aria-hidden><Award size={26} /></span>
                <div>
                  <span className="cap">Ganaste una insignia</span>
                  <b>{INSIGNIA}</b>
                  <span className="sm sec">Ya está en tu perfil.</span>
                </div>
              </div>
            )}
            <div className="vl-b">
              {insignia && <Boton v="primary" tam="lg" onClick={() => { cierra(); ve('perfil'); }}>Ver mi insignia</Boton>}
              <Boton v="secondary" tam="lg" onClick={cierra}>Seguir en Inicio</Boton>
            </div>
          </div>
        </div>
      </>
    );
  }

  const falta = faltaParaVotar(opcion, propio);
  const n = largo(propio);
  const errEnCaja = fallo?.codigo === 'voto_invalido' && opcion === 'otro';
  return (
    <>
      <div className="vel todo" aria-hidden />
      <div className="pop vl" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={`${id}-d`} tabIndex={-1} ref={caja}>
        <div className="vl-l" aria-hidden>
          <Llama pose="saluda" alto={250} alt="" />
        </div>
        <form className="vl-c" onSubmit={envia} noValidate>
          <h2 className="vl-t" id={`${id}-t`}>¿Cómo me llamo?</h2>
          <p className="vl-d" id={`${id}-d`}>Te acompaño en cada clase y todavía no tengo nombre. Ayúdame a elegirlo.</p>
          <fieldset className="vl-ops" disabled={cerrada || enviando}>
            <legend className="oculto">Elige un nombre para la llama</legend>
            {OPCIONES.map((o) => (
              <label key={o.id} className={`vl-op${opcion === o.id ? ' si' : ''}`}>
                <input
                  type="radio" name={`${id}-op`} value={o.id} checked={opcion === o.id}
                  onChange={() => { setOpcion(o.id); setFallo(null); }}
                />
                <span className="vl-op-r" aria-hidden><Check size={14} strokeWidth={3} /></span>
                <span className="sp">
                  <b>{o.t}</b>
                  {o.d && <span className="cap">{o.d}</span>}
                </span>
              </label>
            ))}
          </fieldset>
          {opcion === 'otro' && (
            <div className="vl-otro">
              <label className="lbl" htmlFor={`${id}-n`}>Escribe tu propuesta</label>
              <input
                id={`${id}-n`} className="in" type="text" autoComplete="off" maxLength={MAX_NOMBRE} value={propio}
                disabled={cerrada || enviando} aria-invalid={errEnCaja || undefined}
                aria-describedby={`${id}-h${errEnCaja ? ` ${id}-e` : ''}`}
                onChange={(ev) => { setPropio(ev.target.value); if (fallo?.codigo === 'voto_invalido') setFallo(null); }}
              />
              <span className="cap" id={`${id}-h`}>Hasta {MAX_NOMBRE} letras · {n} de {MAX_NOMBRE}</span>
              {errEnCaja && fallo && <span id={`${id}-e`}><Err>{fallo.texto}</Err></span>}
            </div>
          )}
          {fallo && !errEnCaja && <Err>{fallo.texto}</Err>}
          <div className="vl-b">
            {!cerrada && (
              <Boton v="primary" tam="lg" type="submit" disabled={!!falta || enviando} aria-describedby={falta ? `${id}-f` : undefined}>
                {enviando ? 'Guardando tu voto…' : 'Votar'}
              </Boton>
            )}
            <Boton v="secondary" tam="lg" onClick={cierra}>{cerrada ? 'Cerrar' : 'Ahora no'}</Boton>
          </div>
          {falta && !cerrada && <span className="oculto" id={`${id}-f`}>{falta}</span>}
        </form>
      </div>
    </>
  );
}
