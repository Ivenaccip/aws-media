// Barra de regalo de la ficha: «Llevas el 33 % del camino para obtener tu regalo».
import { Gift } from 'lucide-react';

const TXT: Record<0 | 1 | 2 | 3, string> = {
  0: 'Termina este paso y llevas el 33 % del camino para obtener tu regalo.',
  1: 'Llevas el 33 % del camino para obtener tu regalo.',
  2: 'Llevas el 66 % del camino para obtener tu regalo.',
  3: '¡Llegaste al 100 %! Tu regalo ya es tuyo.',
};

export function Regalo({ pasos }: { pasos: 0 | 1 | 2 | 3 }) {
  const pct = [0, 33, 66, 100][pasos] ?? 0;
  return (
    <div className={`regalo${pasos === 3 ? ' listo' : ''}`} role="group" aria-label="Avance hacia tu regalo">
      <span className="regalo-i"><Gift size={20} aria-hidden /></span>
      <div className="sp">
        <div className="row" style={{ gap: 8 }}>
          <b className="sm">{TXT[pasos]}</b>
          <span className="sp" />
          <span className="regalo-n mono">{pct} %</span>
        </div>
        <div className="regalo-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Avance hacia tu regalo">
          {[0, 1, 2].map((i) => (
            <i key={i} className={i < pasos ? 'ok' : ''} />
          ))}
        </div>
      </div>
      <span className="regalo-p">
        <span className="cap">Tu regalo</span>
        <b>COI</b>
      </span>
    </div>
  );
}
