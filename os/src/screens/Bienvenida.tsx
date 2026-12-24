// Sección 2 · Bienvenida: la llama se presenta en tres mensajes y luego aparece
// «Empezar mi ficha» (revisión del dueño, 3 dic 2026). Sección 3 · Tu premio: COI.
// Orden del flujo (revisión del dueño, dic 2026): ficha → la llama arma tu
// temporada → regalo COI (ventana sobre Inicio) → recorrido (empieza en
// Herramientas, con COI) → Mi roadmap.
import { ArrowRight, Check, Compass, FileText, Route, X } from 'lucide-react';
import { useEffect, useRef } from 'react';

import { Charla } from '../components/Charla';
import { Llama } from '../components/Llama';
import { Regalo } from '../components/Regalo';
import { Shell } from '../components/Shell';
import { Boton, Insignia, Logo } from '../components/ui';
import { caminoDe } from '../data/contenido';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';
import { Inicio } from './Inicio';

// Lo que dice la llama, en orden. Al terminar aparece «Empezar mi ficha».
const DICE = [
  // La llama sigue sin nombre (decisión del dueño del 21 dic 2026): no se le pone ninguno.
  'Soy la llama que te acompañará en Irremplazables OS.',
  'Primero armamos tu ficha en 3 pasos y te enseñaré la plataforma.',
  'Al terminar tu ficha, ¡ganarás tu primera herramienta de IA!',
];

export function Bienvenida() {
  const { e } = useOS();
  return (
    <div className="flujo bv">
      <header className="f-top">
        <Logo />
      </header>
      <div className="f-body bv-c">
        <h1 className="bv-h">Te damos la bienvenida, {pila(e)}</h1>
        <div className="bv-esc">
          <Llama pose="saluda" alto={400} alt="La llama de Irremplazables saluda con los brazos abiertos" />
          <Charla
            dice={DICE}
            fin={<Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Empezar mi ficha</Boton>}
          />
        </div>
      </div>
    </div>
  );
}

// Lo que dice la llama al entregar el regalo. Al terminar aparece el botón.
const DICE_PREMIO = [
  '¡Ganaste tu primera herramienta!\nCOI significa Contexto, Objetivo e Instrucciones.',
  '¡Esta herramienta te ayudará a hacer buenos prompts para que la IA construya lo que quieres lograr!',
  'Encontrarás esta herramienta en la sección de Herramientas.',
];

/** Tu premio: COI. Llega después del rompecabezas como ventana sobre la
 *  página inicial (Inicio); de aquí sigue el recorrido por cada sección. */
export function Premio() {
  const { e, set } = useOS();
  const cam = caminoDe(e.camino);
  const caja = useRef<HTMLDivElement>(null);
  const armado = e.armado;

  useEffect(() => {
    // Si se llega directo (escenarios), el mapa se da por armado.
    if (!armado) set({ armado: true, sencillo: false });
  }, [armado, set]);
  useEffect(() => {
    caja.current?.focus();
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') ve('inicio');
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, []);

  return (
    <>
      <div inert>
        <Shell activa="inicio">
          <Inicio />
        </Shell>
      </div>
      <div className="vel todo" aria-hidden />
      <div className="pop" role="dialog" aria-modal="true" aria-labelledby="pop-t" tabIndex={-1} ref={caja}>
        <button type="button" className="cerrar pop-x" aria-label="Cerrar y quedarme en el inicio" onClick={() => ve('inicio')}>
          <X size={20} aria-hidden />
        </button>
        <Regalo pasos={3} />
        <p className="eb go">Ficha completa · tu regalo</p>
        <h2 className="pop-h" id="pop-t">¡Ganaste tu primera herramienta, {pila(e)}!</h2>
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
              <Insignia tono="glass" ico={Route}>Paso 1 de tu temporada · {cam.nm}</Insignia>
            </div>
          </div>
        </div>
        <div className="pop-esc">
          <Llama pose="celebra" alto={250} alt="La llama celebra con los puños arriba" />
          <Charla
            dice={DICE_PREMIO}
            fin={<Boton v="inverse" tam="lg" ico={Compass} icoDer={ArrowRight} onClick={() => ve('recorrido')}>Ver dónde está mi herramienta</Boton>}
          />
        </div>
      </div>
    </>
  );
}
