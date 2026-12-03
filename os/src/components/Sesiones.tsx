// Sesiones en vivo: la tarjeta de las próximas tres (Inicio) y el aviso de la
// esquina de abajo a la derecha con la siguiente: cuándo, a qué hora y la liga
// a su página en Skool. El lateral se queda solo para navegar.
import { CalendarDays, ChevronDown, ExternalLink } from 'lucide-react';
import { useState } from 'react';

import { CAL } from '../data/contenido';
import { cuando, diaCorto, HORA, HORA_LARGA, HORA_OTRAS, proximas } from '../lib/sesiones';
import { Boton, Tarjeta } from './ui';

export function TarjetaSesiones() {
  const ses = proximas(3);
  return (
    <Tarjeta eb="Próximas sesiones en vivo" titulo="Lleva tu duda">
      <ul className="ses3">
        {ses.map((s, i) => {
          const d = diaCorto(s);
          return (
            <li key={i}>
              <a className={`ss ${s.tipo}`} href={s.url} target="_blank" rel="noopener noreferrer">
                <span className="fecha"><span className="eb">{d.dia}</span><b>{d.n}</b></span>
                <span className="sp">
                  <b>{s.l}</b>
                  <span className="cap">{cuando(s)} · {HORA_LARGA}</span>
                </span>
                <ExternalLink size={14} aria-hidden className="ss-x" />
              </a>
            </li>
          );
        })}
      </ul>
      <a className="ss-cal" href={CAL} target="_blank" rel="noopener noreferrer">Calendario completo en Skool</a>
    </Tarjeta>
  );
}

const CLAVE_AVISO = 'irremplazables-os-aviso';

/** Abierto en la compu; en el teléfono empieza como pastilla. Se recuerda lo que elijas. */
function avisoAbierto(): boolean {
  const g = sessionStorage.getItem(CLAVE_AVISO);
  if (g !== null) return g === '1';
  return !window.matchMedia('(max-width: 760px)').matches;
}

/** El aviso de la siguiente sesión, fijo abajo a la derecha. Se minimiza a una pastilla. */
export function AvisoSesion() {
  const s = proximas(1)[0];
  const [abierto, setAbierto] = useState(avisoAbierto);
  if (!s) return null;
  const pon = (v: boolean) => {
    sessionStorage.setItem(CLAVE_AVISO, v ? '1' : '0');
    setAbierto(v);
  };
  const dia = cuando(s);

  if (!abierto) {
    return (
      <button type="button" className="sch hoy avs-p" onClick={() => pon(true)} aria-label={`Próxima sesión en vivo: ${s.t}, ${dia.toLowerCase()} a las ${HORA}. Ver detalles`}>
        <span className="sch-i"><CalendarDays size={16} aria-hidden /></span>
        <span className="sch-t">{s.t}</span>
        <span className="cd">{dia} · {HORA}</span>
      </button>
    );
  }
  return (
    <aside className="avs" aria-label="Próxima sesión en vivo">
      <div className="avs-cab">
        <span className="avs-i"><CalendarDays size={18} aria-hidden /></span>
        <span className="eb go sp">Próxima sesión en vivo</span>
        <button type="button" className="cerrar" aria-label="Minimizar el aviso" onClick={() => pon(false)}><ChevronDown size={18} aria-hidden /></button>
      </div>
      <b className="avs-t">{s.l}</b>
      <span className="avs-h">{dia} · {HORA}</span>
      <span className="cap">{HORA_OTRAS}</span>
      <Boton v="inverse" tam="sm" icoDer={ExternalLink} href={s.url}>Ir al evento en Skool</Boton>
    </aside>
  );
}
