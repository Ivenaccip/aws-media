// La medalla dibujada: su forma (círculo, hexágono, octágono o escudo) con el
// color de su nivel. Apagada se ve como silueta gris, para que se sepa qué
// falta. La usan Mi perfil (vitrina grande) e Inicio (fila chica).
import { NIVELES, type Avance } from '../lib/medallas';

export function FormaMedalla({ a, tam }: { a: Avance; tam: number }) {
  const I = a.m.ico;
  return (
    <span className={`mdf f-${a.m.forma} n${a.nivel}`} style={{ width: tam, height: tam }} aria-hidden>
      <span className="mdf-i"><I size={Math.round(tam * 0.36)} /></span>
    </span>
  );
}

/** «COI: plata» para lectores de pantalla y para el globo del cursor. */
export const nivelTxt = (a: Avance): string => `${a.m.t}: ${a.nivel ? NIVELES[a.nivel - 1]!.toLowerCase() : 'sin empezar'}`;
