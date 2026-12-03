// La llama habla en globos que salen uno por uno (Bienvenida y ventana del
// regalo). Tocar la conversación adelanta el siguiente; con movimiento reducido
// salen todos juntos. Cuando termina aparece `fin` (el botón para seguir).
import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Lo que tarda en «escribir» cada mensaje y el tiempo para leer el anterior. */
const ESCRIBE = 700;
const lee = (t: string) => Math.min(2400, Math.max(1300, t.length * 30));
const quieto = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

export function Charla({ dice, fin }: { dice: readonly string[]; fin: ReactNode }) {
  // Cuántos mensajes ya dijo la llama.
  const [n, setN] = useState(() => (quieto() ? dice.length : 0));
  const listo = n >= dice.length;
  const cta = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (listo) return;
    const t = window.setTimeout(() => setN(n + 1), ESCRIBE + (n > 0 ? lee(dice[n - 1]!) : 0));
    return () => window.clearTimeout(t);
  }, [n, listo, dice]);

  // Si el botón sale fuera de la vista (ventana chica), se trae a la vista.
  useEffect(() => {
    if (listo) cta.current?.scrollIntoView({ block: 'nearest', behavior: quieto() ? 'auto' : 'smooth' });
  }, [listo]);

  return (
    <div className="bv-chat" onClick={() => !listo && setN(n + 1)}>
      <div className="bv-msjs" aria-live="polite">
        {dice.slice(0, n).map((t) => (
          <p key={t} className="bv-b">{t}</p>
        ))}
      </div>
      {!listo && (
        <p className="bv-b bv-escribe" aria-hidden>
          <i /><i /><i />
        </p>
      )}
      {listo && <div className="bv-cta" ref={cta}>{fin}</div>}
    </div>
  );
}
