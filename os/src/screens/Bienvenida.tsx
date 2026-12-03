// Sección 2 · Bienvenida con la llama y Sección 3 · Tu premio: COI.
// Orden del flujo (revisión del dueño, dic 2026): ficha → la llama arma tu
// temporada → regalo COI (ventana sobre Mi perfil) → recorrido → Mi roadmap.
import { ArrowRight, Check, Compass, FileText, Gift, Route, X } from 'lucide-react';
import { useEffect, useRef } from 'react';

import { Llama } from '../components/Llama';
import { Regalo } from '../components/Regalo';
import { Shell } from '../components/Shell';
import { Boton, Insignia, Logo } from '../components/ui';
import { CAMINOS } from '../data/contenido';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';
import { Perfil } from './Perfil';

const TRES = [
  { n: '01', min: '3 min', t: 'Tu ficha en 3 pasos', d: 'Cuéntanos, contesta tres preguntas y elige tu camino.', prem: false },
  { n: '02', min: '1 min', t: 'Armo tu temporada', d: 'Tus 4 semanas con clases del Aula, pieza por pieza.', prem: false },
  { n: '03', min: 'Tu premio', t: 'COI y un recorrido', d: 'Desbloqueas tu primera herramienta y te enseño dónde está cada cosa.', prem: true },
];

export function Bienvenida() {
  const { e } = useOS();
  return (
    <div className="hero2">
      <div className="tx2">
        <Logo />
        <p className="eb go" style={{ marginTop: 12 }}>Bienvenida</p>
        <h1>Te damos la bienvenida, {pila(e)}</h1>
        <p className="lead">
          Soy la llama y te acompaño estos primeros minutos. Primero armamos tu ficha en 3 pasos, luego armo tu temporada 1 y al final te enseño dónde está cada cosa.
        </p>
        <p className="premio-t">
          <span className="pi"><Gift size={18} aria-hidden /></span>
          <span>Al terminar tu ficha ganas tu primera herramienta: <b>COI</b></span>
        </p>
        <ol className="tres">
          {TRES.map((b) => (
            <li key={b.n} className={`card${b.prem ? ' prem' : ''}`}>
              <span className="n">{b.n} · {b.min}</span>
              <b>{b.t}</b>
              <span className="sm sec">{b.d}</span>
            </li>
          ))}
        </ol>
        <div className="row wrap" style={{ marginTop: 4 }}>
          <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Empezar mi ficha</Boton>
        </div>
        <p className="cap">Son 4 minutos en total. Después puedes repetir el recorrido desde tu perfil.</p>
      </div>
      <div className="ll-w">
        <span className="say">Hola, {pila(e)}. Yo te guío.</span>
        <Llama pose="saluda" alto={460} alt="La llama de Irremplazables saluda con los brazos abiertos" />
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
