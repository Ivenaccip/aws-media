// Sesiones en vivo: el aviso de la esquina de abajo a la derecha con la siguiente: cuándo, a qué
// hora y la liga al calendario de Skool. Sale del calendario REAL de Skool (lib/sesiones.ts →
// /api/os/sesiones, por StickyHive). Si no hay calendario, el aviso no sale.
//
// La campana (19 dic 2026, la pidió el dueño): suena una vez cuando la sesión empieza, si el OS
// está abierto (aunque sea en otra pestaña) o si se abre en sus primeros 10 minutos. No se repite
// al recargar ni con dos pestañas. Se silencia con el botón del aviso y se recuerda. El navegador
// solo deja sonar después de un primer toque en la página: en el teléfono, ese toque la «despierta».
import { Bell, BellOff, CalendarDays, ChevronDown, ExternalLink } from 'lucide-react';
import { useEffect, useState } from 'react';

import urlCampana from '../assets/sonidos/campana.mp3';
import { CAL } from '../data/contenido';
import {
  cuando, debeSonar, enVivo, esDescanso, horaCdmx, horaOtras, leerSesiones, marcaCampana, msAlCambio, siguiente, type Sesion,
} from '../lib/sesiones';
import { Boton } from './ui';

const CLAVE_AVISO = 'irremplazables-os-aviso';
const CLAVE_SILENCIO = 'irremplazables-os-campana-silencio';
const CLAVE_SONO = 'irremplazables-os-campana-sono';
/** Los temporizadores del navegador no aguantan más de ~24 días; se vuelve a medir antes. */
const ESPERA_MAX_MS = 6 * 3_600_000;

const lee = (k: string): string | null => {
  try {
    return window.localStorage.getItem(k);
  } catch {
    return null;
  }
};
const escribe = (k: string, v: string) => {
  try {
    window.localStorage.setItem(k, v);
  } catch {
    // modo privado o sin espacio: la campana podría repetirse, nada más
  }
};

let audio: HTMLAudioElement | null = null;
function campana(): HTMLAudioElement {
  if (!audio) {
    audio = new Audio(urlCampana);
    audio.preload = 'auto';
    audio.volume = 0.7;
  }
  return audio;
}
function suena() {
  const a = campana();
  a.muted = false;
  a.currentTime = 0;
  void a.play().catch(() => undefined); // sin un toque previo el navegador no deja: no pasa nada
}

/** Safari en el teléfono solo deja sonar un audio que ya se tocó con un gesto: el primer toque lo «despierta» en silencio. */
function useDespertarAudio() {
  useEffect(() => {
    const quitar = () => {
      window.removeEventListener('pointerdown', despierta);
      window.removeEventListener('keydown', despierta);
    };
    function despierta() {
      quitar();
      const a = campana();
      a.muted = true;
      void a.play().then(() => {
        a.pause();
        a.currentTime = 0;
      }).catch(() => undefined).finally(() => {
        a.muted = false;
      });
    }
    window.addEventListener('pointerdown', despierta);
    window.addEventListener('keydown', despierta);
    return quitar;
  }, []);
}

/** La siguiente sesión y la hora con la que se calculó «Hoy» y «En vivo». Cambia justo cuando empieza o termina, y cada minuto. */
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
  useEffect(() => {
    const ms = msAlCambio(lista, ahora);
    if (ms === null) return;
    const t = window.setTimeout(() => setAhora(new Date()), Math.min(Math.max(ms, 0) + 500, ESPERA_MAX_MS));
    return () => window.clearTimeout(t);
  }, [lista, ahora]);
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
  const [silencio, setSilencio] = useState(() => lee(CLAVE_SILENCIO) === '1');
  useDespertarAudio();
  useEffect(() => {
    if (!s || !debeSonar(s, ahora, lee(CLAVE_SONO), silencio)) return;
    escribe(CLAVE_SONO, marcaCampana(s)); // antes de sonar: otra pestaña ya no suena
    suena();
  }, [s, ahora, silencio]);
  if (!s) return null;
  const pon = (v: boolean) => {
    sessionStorage.setItem(CLAVE_AVISO, v ? '1' : '0');
    setAbierto(v);
  };
  const alterna = () => {
    const callar = !silencio;
    escribe(CLAVE_SILENCIO, callar ? '1' : '0');
    if (!callar) {
      // al activarla suena una vez para que se oiga cómo es; cuenta como la de esta sesión
      if (debeSonar(s, new Date(), lee(CLAVE_SONO), false)) escribe(CLAVE_SONO, marcaCampana(s));
      suena();
    }
    setSilencio(callar);
  };
  const dia = cuando(s, ahora);
  const h = horaCdmx(s);
  if (esDescanso(s)) return <AvisoDescanso s={s} dia={dia} abierto={abierto} pon={pon} />;
  const vivo = enVivo(s, ahora);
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
  const txtCampana = silencio ? 'Activar la campana cuando empiece la sesión' : 'Silenciar la campana';
  return (
    <aside className="avs" aria-label={vivo ? 'Sesión en vivo ahora' : 'Próxima sesión en vivo'}>
      <div className="avs-cab">
        <span className="avs-i"><CalendarDays size={18} aria-hidden /></span>
        <span className="eb go sp">{vivo ? 'En vivo ahora' : 'Próxima sesión en vivo'}</span>
        <button type="button" className="cerrar avs-son" aria-label={txtCampana} title={txtCampana} onClick={alterna}>
          {silencio ? <BellOff size={18} aria-hidden /> : <Bell size={18} aria-hidden />}
        </button>
        <button type="button" className="cerrar" aria-label="Minimizar el aviso" onClick={() => pon(false)}><ChevronDown size={18} aria-hidden /></button>
      </div>
      <b className="avs-t">{s.titulo}</b>
      <span className="avs-h">{vivo ? `Empezó a las ${h}` : `${dia} · ${h}`}</span>
      <span className="cap">{horaOtras(s)}</span>
      <Boton v="inverse" tam="sm" icoDer={ExternalLink} href={CAL}>{vivo ? 'Entrar en Skool' : 'Ir al evento en Skool'}</Boton>
    </aside>
  );
}

/** Un día de descanso del equipo: dice qué día es y nada más (ni hora, ni botón, ni campana). */
function AvisoDescanso({ s, dia, abierto, pon }: { s: Sesion; dia: string; abierto: boolean; pon: (v: boolean) => void }) {
  if (!abierto) {
    return (
      <button type="button" className="sch hoy avs-p" onClick={() => pon(true)} aria-label={`${s.titulo}, ${dia.toLowerCase()}. Ver detalles`}>
        <span className="sch-i"><CalendarDays size={16} aria-hidden /></span>
        <span className="sch-t">{s.titulo}</span>
        <span className="cd">{dia}</span>
      </button>
    );
  }
  return (
    <aside className="avs" aria-label="Descanso del equipo">
      <div className="avs-cab">
        <span className="avs-i"><CalendarDays size={18} aria-hidden /></span>
        <span className="eb go sp">Descanso del equipo</span>
        <button type="button" className="cerrar" aria-label="Minimizar el aviso" onClick={() => pon(false)}><ChevronDown size={18} aria-hidden /></button>
      </div>
      <b className="avs-t">{s.titulo}</b>
      <span className="avs-h">{dia}</span>
    </aside>
  );
}
