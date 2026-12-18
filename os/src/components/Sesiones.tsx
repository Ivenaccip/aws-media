// Sesiones en vivo: el aviso de la esquina de abajo a la derecha con la siguiente: cuándo, a qué
// hora y la liga al calendario de Skool. Sale del calendario REAL de Skool (lib/sesiones.ts →
// /api/os/sesiones, por StickyHive). Si no hay calendario, el aviso no sale.
import { CalendarDays, ChevronDown, ExternalLink } from 'lucide-react';
import { useEffect, useState } from 'react';

import { CAL } from '../data/contenido';
import { cuando, enVivo, horaCdmx, horaOtras, leerSesiones, siguiente, type Sesion } from '../lib/sesiones';
import { Boton } from './ui';

const CLAVE_AVISO = 'irremplazables-os-aviso';

/** La siguiente sesión y la hora con la que se calculó «Hoy» y «En vivo» (se refresca cada minuto). */
export function useProximaSesion(): { s: Sesion | undefined; ahora: Date } {
  const [lista, setLista] = useState<Sesion[]>([]);
  const [ahora, setAhora] = useState(() => new Date());
  useEffect(() => {
    let vivo = true;
    void leerSesiones().then((l) => {
      if (vivo) setLista(l);
    });
    const t = window.setInterval(() => setAhora(new Date()), 60_000);
    return () => {
      vivo = false;
      window.clearInterval(t);
    };
  }, []);
  return { s: siguiente(lista, ahora), ahora };
}

/** Abierto en la compu; en el teléfono empieza como pastilla. Se recuerda lo que elijas. */
function avisoAbierto(): boolean {
  const g = sessionStorage.getItem(CLAVE_AVISO);
  if (g !== null) return g === '1';
  return !window.matchMedia('(max-width: 760px)').matches;
}

/** El aviso de la siguiente sesión, fijo abajo a la derecha. Se minimiza a una pastilla. */
export function AvisoSesion() {
  const { s, ahora } = useProximaSesion();
  const [abierto, setAbierto] = useState(avisoAbierto);
  if (!s) return null;
  const pon = (v: boolean) => {
    sessionStorage.setItem(CLAVE_AVISO, v ? '1' : '0');
    setAbierto(v);
  };
  const vivo = enVivo(s, ahora);
  const dia = cuando(s, ahora);
  const h = horaCdmx(s);
  const corta = vivo ? `En vivo · empezó ${h}` : `${dia} · ${h}`;

  if (!abierto) {
    return (
      <button type="button" className="sch hoy avs-p" onClick={() => pon(true)} aria-label={vivo ? `Sesión en vivo ahora: ${s.titulo}, empezó a las ${h}. Ver detalles` : `Próxima sesión en vivo: ${s.titulo}, ${dia.toLowerCase()} a las ${h}. Ver detalles`}>
        <span className="sch-i"><CalendarDays size={16} aria-hidden /></span>
        <span className="sch-t">{s.titulo}</span>
        <span className="cd">{corta}</span>
      </button>
    );
  }
  return (
    <aside className="avs" aria-label={vivo ? 'Sesión en vivo ahora' : 'Próxima sesión en vivo'}>
      <div className="avs-cab">
        <span className="avs-i"><CalendarDays size={18} aria-hidden /></span>
        <span className="eb go sp">{vivo ? 'En vivo ahora' : 'Próxima sesión en vivo'}</span>
        <button type="button" className="cerrar" aria-label="Minimizar el aviso" onClick={() => pon(false)}><ChevronDown size={18} aria-hidden /></button>
      </div>
      <b className="avs-t">{s.titulo}</b>
      <span className="avs-h">{vivo ? `Empezó a las ${h}` : `${dia} · ${h}`}</span>
      <span className="cap">{horaOtras(s)}</span>
      <Boton v="inverse" tam="sm" icoDer={ExternalLink} href={CAL}>{vivo ? 'Entrar en Skool' : 'Ir al evento en Skool'}</Boton>
    </aside>
  );
}
