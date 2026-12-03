// Barra de regalo de la ficha. Es la única barra de avance: cada paso vale un
// tercio y el tercio del paso en curso se va llenando mientras la persona
// contesta (paso 1: las cuatro cosas que nos cuenta; paso 2: las tres preguntas).
import { Gift } from 'lucide-react';

const BASE = [0, 33, 66, 100] as const;

function texto(pasos: 0 | 1 | 2 | 3, p: number, pct: number): string {
  if (pasos === 3) return '¡Llegaste al 100 %! Tu regalo ya es tuyo.';
  if (pasos === 2) return 'Llevas el 66 % del camino. Elige tu camino, arma tu temporada y el regalo es tuyo.';
  if (pasos === 1) {
    if (p >= 1) return 'Ya contestaste las tres. Sigue y aseguras el 66 % del camino para tu regalo.';
    return `Llevas el ${pct} % del camino para tu regalo. Cada respuesta te acerca al 66 %.`;
  }
  if (p <= 0) return 'Cuéntanos qué quieres lograr: cada cosa que nos digas llena tu barra hacia el regalo.';
  if (p >= 1) return 'Nos contaste las cuatro cosas. Sigue y aseguras el 33 % del camino para tu regalo.';
  return `Llevas el ${pct} % del camino para tu regalo. Cuéntanos más y llegas al 33 %.`;
}

/** `pasos`: pasos terminados (0..3). `parcial`: cuánto va del paso en curso (0..1). */
export function Regalo({ pasos, parcial = 0 }: { pasos: 0 | 1 | 2 | 3; parcial?: number }) {
  const p = pasos === 3 ? 0 : Math.max(0, Math.min(1, parcial));
  const pct = pasos === 3 ? 100 : Math.round(BASE[pasos] + 33 * p);
  const lleno = (i: number) => (i < pasos ? 1 : i === pasos ? p : 0);
  return (
    <div className={`regalo${pasos === 3 ? ' listo' : ''}`} role="group" aria-label="Avance hacia tu regalo">
      <span className="regalo-i"><Gift size={20} aria-hidden /></span>
      <div className="sp">
        <div className="row" style={{ gap: 8 }}>
          <b className="sm">{texto(pasos, p, pct)}</b>
          <span className="sp" />
          <span className="regalo-n mono">{pct} %</span>
        </div>
        <div className="regalo-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Avance hacia tu regalo">
          {[0, 1, 2].map((i) => (
            <i key={i} className={i < pasos ? 'ok' : ''}>
              <b style={{ width: lleno(i) * 100 + '%' }} />
            </i>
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
