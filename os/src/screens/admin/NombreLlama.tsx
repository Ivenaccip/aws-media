// «Nombre de la llama»: cómo va la votación (24 dic 2026). Total, quiénes vieron la ventana, el conteo
// por opción y los nombres que propuso la gente. SOLO LECTURA. Las propuestas las escribe la gente: se
// pintan como texto (React escapa), nunca como HTML. Fuera de local, sin API es un error, no la muestra.
import { RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Barra, Boton, Err, Insignia, Tarjeta } from '../../components/ui';
import { pedirRuta, type Resultado } from '../../lib/admin/api';
import { aConteo, muestraConteo, participacion, RUTA_ADMIN_LLAMA, type ConteoLlama } from '../../lib/admin/llama';
import { cierreTxt } from '../../lib/llama';
import { esLocal } from '../../lib/sesion';

const SIN_BACK = 'El conteo todavía no está en este entorno: falta el back de la votación (lo sube Fase 1).';
const RARO = 'El conteo respondió algo que no entendimos. Inténtalo en unos minutos.';

async function leer(): Promise<Resultado<ConteoLlama>> {
  const r = await pedirRuta<unknown>(RUTA_ADMIN_LLAMA, muestraConteo());
  if (r.tipo === 'error') return r;
  if (r.tipo === 'muestra' && !esLocal()) return { tipo: 'error', motivo: SIN_BACK };
  const c = aConteo(r.datos);
  if (!c) return { tipo: 'error', motivo: RARO };
  return r.tipo === 'muestra' ? { tipo: 'muestra', datos: c, motivo: r.motivo } : { tipo: 'real', datos: c };
}

export function NombreLlama() {
  const [r, setR] = useState<Resultado<ConteoLlama> | null>(null);
  const [cargando, setCargando] = useState(true);
  const [vuelta, setVuelta] = useState(0);
  useEffect(() => {
    let vivo = true;
    setCargando(true);
    void leer().then((x) => {
      if (vivo) {
        setR(x);
        setCargando(false);
      }
    });
    return () => {
      vivo = false;
    };
  }, [vuelta]);
  const otraVez = () => setVuelta((n) => n + 1);

  return (
    <div className="stack">
      <div className="adm-acciones">
        <span className="sp" />
        <Boton tam="sm" v="ghost" ico={RefreshCw} onClick={otraVez} aria-busy={cargando}>Actualizar</Boton>
      </div>
      {!r ? (
        <p className="sub" role="status">Leyendo…</p>
      ) : r.tipo === 'error' ? (
        <div className="adm-vacio">
          <Err>{r.motivo}</Err>
          <Boton tam="sm" ico={RefreshCw} onClick={otraVez}>Intentar otra vez</Boton>
        </div>
      ) : (
        <div className={cargando ? 'adm-cargando' : undefined} aria-busy={cargando}>
          <Conteo c={r.datos} muestra={r.tipo === 'muestra'} />
        </div>
      )}
    </div>
  );
}

function Conteo({ c, muestra }: { c: ConteoLlama; muestra: boolean }) {
  const dia = cierreTxt(c.cierra);
  const pct = participacion(c);
  const filas: readonly [string, number][] = [['Lama', c.conteo.lama], ['Lami', c.conteo.lami], ['Otro nombre', c.conteo.otro]];
  const max = Math.max(1, ...filas.map(([, n]) => n));
  return (
    <div className="stack">
      {muestra && <p className="sm sec">Muestra local: no hay API detrás de esta página.</p>}
      <Tarjeta
        eb="Votación del nombre de la llama"
        titulo={`${c.total} ${c.total === 1 ? 'voto' : 'votos'}`}
        extra={<Insignia tono={c.abierta ? 'brand' : 'neutral'}>{c.abierta ? (dia ? `Abierta · cierra el ${dia}` : 'Abierta') : 'Cerrada'}</Insignia>}
      >
        <p className="sm sec">
          {c.vistos} {c.vistos === 1 ? 'persona vio' : 'personas vieron'} la ventana{pct ? ` · votó el ${pct}` : ''}.
        </p>
        <ul className="ll-cnt">
          {filas.map(([t, n]) => (
            <li key={t}>
              <span className="ll-cnt-t"><b>{t}</b><span className="sm sec">{n} {n === 1 ? 'voto' : 'votos'}</span></span>
              <Barra valor={n} max={max} etiqueta={`${t}: ${n} votos`} />
            </li>
          ))}
        </ul>
      </Tarjeta>
      <Tarjeta eb="Lo que escribió la gente" titulo="Nombres propuestos">
        {c.propuestas.length ? (
          <ol className="ll-prop">
            {c.propuestas.map((p, i) => (
              <li key={`${i}-${p.nombre}`}>
                <span className="ll-prop-n">{p.nombre}</span>
                <span className="sm sec">{p.votos} {p.votos === 1 ? 'voto' : 'votos'}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="sm sec">Nadie ha propuesto otro nombre todavía.</p>
        )}
      </Tarjeta>
    </div>
  );
}
