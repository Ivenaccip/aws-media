// La llama habla en UN globo cuyo texto va cambiando (Bienvenida y ventana del
// regalo): puntitos de «escribiendo», la frase, y así hasta la última. El globo
// guarda el alto de la frase más larga para que nada brinque al cambiar. Tocar
// la conversación adelanta; al terminar aparece `fin` (el botón para seguir) y
// los puntos de abajo dejan volver a leer cualquier frase. Con movimiento
// reducido el globo muestra todas las frases juntas, sin animación.
import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Lo que tarda en «escribir» y el tiempo para leer cada frase antes de cambiarla. */
const ESCRIBE = 700;
const lee = (t: string) => Math.min(5000, Math.max(2000, t.length * 50));
const quieto = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

export function Charla({ dice, fin }: { dice: readonly string[]; fin: ReactNode }) {
  const [quieta] = useState(quieto);
  const ult = dice.length - 1;
  // n: la frase en curso; habla: false mientras escribe (puntitos).
  const [n, setN] = useState(quieta ? ult : 0);
  const [habla, setHabla] = useState(quieta);
  // Ya terminó: la frase que la persona eligió volver a leer.
  const [vuelve, setVuelve] = useState<number | null>(null);
  const listo = n === ult && habla;
  const ve = vuelve ?? n;
  const cta = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (listo) return;
    const t = window.setTimeout(() => {
      if (!habla) return setHabla(true);
      setN(n + 1);
      setHabla(false);
    }, habla ? lee(dice[n]!) : ESCRIBE);
    return () => window.clearTimeout(t);
  }, [n, habla, listo, dice]);

  // Si el botón sale fuera de la vista (ventana chica), se trae a la vista.
  useEffect(() => {
    if (listo) cta.current?.scrollIntoView({ block: 'nearest', behavior: quieta ? 'auto' : 'smooth' });
  }, [listo, quieta]);

  // Un toque: si escribe, que diga ya la frase; si ya la dijo, la siguiente.
  const adelanta = () => {
    if (listo) return;
    if (habla) setN(n + 1);
    else setHabla(true);
  };

  if (quieta) {
    return (
      <div className="bv-chat">
        <div className="bv-b bv-uno todo">
          {dice.map((t) => <p key={t}>{t}</p>)}
        </div>
        <div className="bv-cta" ref={cta}>{fin}</div>
      </div>
    );
  }

  return (
    <div className={`bv-chat${listo ? ' listo' : ''}`} onClick={adelanta}>
      <div className="bv-b bv-uno">
        <div className="bv-caja" aria-hidden>
          {dice.map((t, k) => (
            <p key={t} className={habla && k === ve ? 'on' : undefined}>{t}</p>
          ))}
          {!habla && <span className="bv-escribe"><i /><i /><i /></span>}
        </div>
        {dice.length > 1 && (
          <div className="bv-pts">
            {dice.map((t, k) =>
              listo ? (
                <button
                  key={t}
                  type="button"
                  className="bv-pt"
                  aria-label={`Leer otra vez la frase ${k + 1} de ${dice.length}`}
                  aria-current={k === ve ? 'true' : undefined}
                  onClick={() => setVuelve(k)}
                >
                  <i className={`dot${k === ve ? ' on' : ''}`} />
                </button>
              ) : (
                <span key={t} className="bv-pt" aria-hidden>
                  <i className={`dot${k === n ? ' on' : ''}`} />
                </span>
              ),
            )}
          </div>
        )}
      </div>
      {/* Para lectores de pantalla: la frase que está en el globo. */}
      <p className="oculto" aria-live="polite">{habla ? dice[ve] : ''}</p>
      {listo && <div className="bv-cta" ref={cta}>{fin}</div>}
    </div>
  );
}
