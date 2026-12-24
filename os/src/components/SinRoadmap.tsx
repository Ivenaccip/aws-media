// Lo que sale mientras llega el roadmap del camino, o si no llegó (lib/roadmap.ts). Fuera de
// local nunca se cae a la repostería de muestra: se dice qué pasó y se ofrece intentar otra vez.
import { ArrowRight, LogIn, RotateCcw } from 'lucide-react';

import { SKOOL } from '../data/contenido';
import type { VistaRoadmap } from '../lib/roadmap';
import { ve } from '../lib/router';
import { useOS } from '../state/store';
import { Boton } from './ui';

/** `oscuro`: va dentro de la parte negra de Inicio. */
export function SinRoadmap({ r, otraVez, oscuro }: { r: Exclude<VistaRoadmap, { tipo: 'listo' }>; otraVez: () => void; oscuro?: boolean }) {
  const { cerrar } = useOS();
  const caja = oscuro ? 'n1-aviso' : 'card soft';
  if (r.tipo === 'cargando') {
    return (
      <div className={caja} role="status" aria-live="polite">
        <p className={oscuro ? 'sm' : 'sm sec'}>Cargando tu roadmap…</p>
      </div>
    );
  }
  const vencida = r.codigo === 'sin_sesion';
  return (
    <div className={`${caja} stack8`} role="alert">
      <b>{vencida ? 'Tu sesión venció' : 'No pudimos traer tu roadmap'}</b>
      <p className="sm">{r.texto}</p>
      <div className="row wrap" style={{ marginTop: 4 }}>
        {vencida ? (
          <Boton v={oscuro ? 'primary' : 'inverse'} ico={LogIn} onClick={() => { cerrar(); ve('entrar'); }}>Entrar otra vez</Boton>
        ) : (
          <>
            <Boton v={oscuro ? 'primary' : 'inverse'} ico={RotateCcw} onClick={otraVez}>Intentar otra vez</Boton>
            <Boton v="ghost" inv={!!oscuro} href={SKOOL} icoDer={ArrowRight}>Avisar en Skool</Boton>
          </>
        )}
      </div>
    </div>
  );
}
