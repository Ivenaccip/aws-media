// Barra de regalo de la ficha. Es la única barra de avance: cada paso vale un
// tercio y el tercio del paso en curso se va llenando mientras la persona
// contesta (paso 1: lo que vamos entendiendo de su texto; paso 2: las tres
// preguntas).
// El regalo se mueve: al llegar se sacude un par de veces y, cada vez que la
// barra avanza, brinca. Con movimiento reducido se queda quieto.
import { Gift } from 'lucide-react';
import { useEffect, useRef } from 'react';

const BASE = [0, 33, 66, 100] as const;

function texto(pasos: 0 | 1 | 2 | 3, p: number, pct: number): string {
  if (pasos === 3) return '¡Llegaste al 100\u00a0%! Tu regalo ya es tuyo.';
  if (pasos === 2) return 'Llevas el 66\u00a0% del camino. Elige tu camino, arma tu ruta personalizada y el regalo es tuyo.';
  if (pasos === 1) {
    if (p >= 1) return 'Ya contestaste las tres. Sigue y aseguras el 66\u00a0% del camino para tu regalo.';
    return `Llevas el ${pct}\u00a0% del camino para tu regalo. Cada respuesta te acerca al 66\u00a0%.`;
  }
  if (p <= 0) return 'Cuéntanos qué quieres lograr: cada cosa que nos digas llena tu barra hacia el regalo.';
  if (p >= 1) return '¡Nos contaste todo lo que necesitamos! Sigue y aseguras el 33\u00a0% del camino para tu regalo.';
  return `Llevas el ${pct}\u00a0% del camino para tu regalo. Cuéntanos más y llegas al 33\u00a0%.`;
}

/** Brinco del regalo cuando la barra avanza. */
const BRINCO: Keyframe[] = [
  { transform: 'none' },
  { transform: 'translateY(-9px) scale(1.14) rotate(-8deg)', offset: 0.35 },
  { transform: 'translateY(0) scale(.94) rotate(4deg)', offset: 0.65 },
  { transform: 'none' },
];
const quieto = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

/** `pasos`: pasos terminados (0..3). `parcial`: cuánto va del paso en curso (0..1). */
export function Regalo({ pasos, parcial = 0 }: { pasos: 0 | 1 | 2 | 3; parcial?: number }) {
  const p = pasos === 3 ? 0 : Math.max(0, Math.min(1, parcial));
  const pct = pasos === 3 ? 100 : Math.round(BASE[pasos] + 33 * p);
  const lleno = (i: number) => (i < pasos ? 1 : i === pasos ? p : 0);
  const caja = useRef<HTMLSpanElement>(null);
  const antes = useRef(pct);

  useEffect(() => {
    if (pct > antes.current && !quieto()) {
      caja.current?.animate(BRINCO, { duration: 650, easing: 'cubic-bezier(.34, 1.56, .64, 1)' });
    }
    antes.current = pct;
  }, [pct]);

  return (
    <div className={`regalo${pasos === 3 ? ' listo' : ''}`} role="group" aria-label="Avance hacia tu regalo">
      <span className="regalo-i" ref={caja}><Gift size={20} aria-hidden /></span>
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
        <b>COI sin límite</b>
      </span>
    </div>
  );
}
