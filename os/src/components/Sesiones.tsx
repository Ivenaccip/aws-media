// Próximas sesiones: tarjeta compacta para Mi perfil (la barra de arriba ya
// muestra hoy y mañana). El lateral se queda solo para navegar.
import { ExternalLink } from 'lucide-react';

import { CAL } from '../data/contenido';
import { cuando, diaCorto, HORA_LARGA, proximas } from '../lib/sesiones';
import { Tarjeta } from './ui';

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
