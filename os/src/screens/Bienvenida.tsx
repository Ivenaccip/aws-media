// Sección 2 · Bienvenida: la llama se presenta en tres mensajes y luego aparece
// «Empezar mi ficha» (revisión del dueño, 3 dic 2026). Sección 3 · Tu premio: COI.
// Orden del flujo (revisión del dueño, dic 2026): ficha → la llama arma tu
// temporada → regalo COI (ventana sobre Mi perfil) → recorrido → Mi roadmap.
import { ArrowRight, Check, Compass, FileText, Route, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Llama } from '../components/Llama';
import { Regalo } from '../components/Regalo';
import { Shell } from '../components/Shell';
import { Boton, Insignia, Logo } from '../components/ui';
import { CAMINOS, LLAMA } from '../data/contenido';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';
import { Perfil } from './Perfil';

// Lo que dice la llama, en orden. Al terminar aparece «Empezar mi ficha».
const DICE = [
  `Soy la llama ${LLAMA} y te acompañaré en Irremplazables OS.`,
  'Primero armamos tu ficha en 3 pasos y te enseñaré la plataforma.',
  'Al terminar tu ficha, ¡ganarás tu primera herramienta de IA!',
];
/** Lo que tarda en «escribir» cada mensaje y el tiempo para leer el anterior. */
const ESCRIBE = 700;
const lee = (t: string) => Math.min(2400, Math.max(1300, t.length * 30));
const quieto = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

export function Bienvenida() {
  const { e } = useOS();
  // Cuántos mensajes ya dijo la llama (con movimiento reducido salen todos juntos).
  const [n, setN] = useState(() => (quieto() ? DICE.length : 0));
  const listo = n >= DICE.length;

  useEffect(() => {
    if (listo) return;
    const t = window.setTimeout(() => setN(n + 1), ESCRIBE + (n > 0 ? lee(DICE[n - 1]!) : 0));
    return () => window.clearTimeout(t);
  }, [n, listo]);

  return (
    <div className="flujo bv">
      <header className="f-top">
        <Logo />
      </header>
      <div className="f-body bv-c">
        <h1 className="bv-h">Te damos la bienvenida, {pila(e)}</h1>
        <div className="bv-esc">
          <Llama pose="saluda" alto={400} alt="La llama de Irremplazables saluda con los brazos abiertos" />
          {/* Tocar la conversación adelanta el siguiente mensaje. */}
          <div className="bv-chat" onClick={() => !listo && setN(n + 1)}>
            <div className="bv-msjs" aria-live="polite">
              {DICE.slice(0, n).map((t) => (
                <p key={t} className="bv-b">{t}</p>
              ))}
            </div>
            {!listo && (
              <p className="bv-b bv-escribe" aria-hidden>
                <i /><i /><i />
              </p>
            )}
            {listo && (
              <div className="bv-cta">
                <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Empezar mi ficha</Boton>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

/** Tu premio: COI. Llega después del rompecabezas como ventana sobre la
 *  página inicial (Mi perfil); de aquí sigue el recorrido por cada sección. */
export function Premio() {
  const { e, set } = useOS();
  const cam = CAMINOS[e.camino] ?? CAMINOS[0]!;
  const caja = useRef<HTMLDivElement>(null);
  const armado = e.armado;

  useEffect(() => {
    // Si se llega directo (escenarios), el mapa se da por armado.
    if (!armado) set({ armado: true, sencillo: false });
  }, [armado, set]);
  useEffect(() => {
    caja.current?.focus();
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') ve('perfil');
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, []);

  return (
    <>
      <div inert>
        <Shell activa="perfil">
          <Perfil />
        </Shell>
      </div>
      <div className="vel todo" aria-hidden />
      <div className="pop" role="dialog" aria-modal="true" aria-labelledby="pop-t" tabIndex={-1} ref={caja}>
        <button type="button" className="cerrar pop-x" aria-label="Cerrar y quedarme en mi perfil" onClick={() => ve('perfil')}>
          <X size={20} aria-hidden />
        </button>
        <Regalo pasos={3} />
        <div className="pop-c">
          <div className="pop-tx">
            <p className="eb go">Ficha completa · tu regalo</p>
            <h2 className="pop-h" id="pop-t">¡Ganaste tu primera herramienta, {pila(e)}!</h2>
            <p className="lead">Por terminar tu ficha desbloqueaste COI. Ya está en tus herramientas y es el primer paso de tu temporada.</p>
            <div className="gana">
              <span className="gi"><FileText size={30} aria-hidden /></span>
              <div className="sp">
                <p className="eb oro">Herramienta desbloqueada</p>
                <b>COI</b>
                <p className="sm" style={{ color: 'var(--text-on-inverse-muted)' }}>
                  Contexto, Objetivo e Instrucciones. Escribes una vez quién eres y qué necesitas, lo guardas en tu Biblioteca y lo pegas en tu IA cuando haga falta.
                </p>
                <div className="wrapx" style={{ marginTop: 14 }}>
                  <Insignia tono="brand" ico={Check}>Tuya desde hoy</Insignia>
                  <Insignia tono="glass" ico={Route}>Paso 1 de tu temporada</Insignia>
                </div>
              </div>
            </div>
            <p className="temp-l">
              <Route size={18} aria-hidden />
              <span>Tu temporada 1: <b>{cam.nm}</b> · 4 semanas · 16 pasos</span>
            </p>
            <div className="row wrap">
              <Boton v="inverse" tam="lg" ico={Compass} icoDer={ArrowRight} onClick={() => ve('recorrido')}>Ver dónde está cada cosa</Boton>
              <Boton onClick={() => ve('herramientas')}>Usar mi COI ahora</Boton>
            </div>
          </div>
          <div className="pop-ll">
            <span className="say">Te lo ganaste. Ahora te enseño dónde está cada cosa.</span>
            <Llama pose="celebra" alto={300} alt="La llama celebra con los puños arriba" />
          </div>
        </div>
      </div>
    </>
  );
}
