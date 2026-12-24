// «Preguntas a la clase»: qué le preguntan los miembros a «Pregúntale a la clase» (24 dic 2026). SOLO LECTURA.
// Arriba, las que las clases no contestan (lo que más le sirve al dueño para hacer clases nuevas); filtro por
// cobertura y «Ver más». Las preguntas las escribe la gente: se pintan como texto (React escapa), nunca como
// HTML. Fuera de local, sin API es un error que lo dice, no la muestra. `total` y `por_clase` respetan el
// filtro; el total general sale de `por_cobertura` (últimos 30 días, sin filtro).
import { RefreshCw } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Barra, Boton, Err, Insignia, Pestanas, Tarjeta, type Tono } from '../../components/ui';
import { pedirRuta, type Resultado } from '../../lib/admin/api';
import {
  aPreguntas, diaTxt, filtrar, muestraPreguntas, NOMBRE, nombreCobertura, ORDEN, rutaPreguntas, sumaCobertura,
  type Filtro, type PreguntaAdmin, type PreguntasAdmin,
} from '../../lib/admin/preguntas';
import { esLocal } from '../../lib/sesion';

const SIN_BACK = 'Las preguntas todavía no están en este entorno: falta el back que las guarda (lo sube Fase 1).';
const RARO = 'Las preguntas respondieron algo que no entendimos. Inténtalo en unos minutos.';
const TONO: Record<string, Tono> = { ninguna: 'warning', parcial: 'soft', alta: 'success' };

async function leer(filtro: Filtro, siguiente: string | null): Promise<Resultado<PreguntasAdmin>> {
  const r = await pedirRuta<unknown>(rutaPreguntas(filtro, siguiente), muestraPreguntas(filtro, siguiente));
  if (r.tipo === 'error') return r;
  if (r.tipo === 'muestra' && !esLocal()) return { tipo: 'error', motivo: SIN_BACK };
  const p = aPreguntas(r.datos);
  if (!p) return { tipo: 'error', motivo: RARO };
  return r.tipo === 'muestra' ? { tipo: 'muestra', datos: p, motivo: r.motivo } : { tipo: 'real', datos: p };
}

interface Vista {
  /** El resumen (total, por cobertura, por clase) es el de la primera página del filtro puesto. */
  resumen: PreguntasAdmin;
  lista: PreguntaAdmin[];
  siguiente: string | null;
  muestra: boolean;
}

export function Preguntas() {
  const [filtro, setFiltro] = useState<Filtro>('ninguna');
  const [v, setV] = useState<Vista | null>(null);
  const [error, setError] = useState('');
  const [cargando, setCargando] = useState(true);
  const [vuelta, setVuelta] = useState(0);
  const [mas, setMas] = useState<{ cargando: boolean; error: string }>({ cargando: false, error: '' });
  const nuevas = useRef<number | null>(null);
  const lista = useRef<HTMLOListElement>(null);

  useEffect(() => {
    let vivo = true;
    setCargando(true);
    setMas({ cargando: false, error: '' });
    void leer(filtro, null).then((r) => {
      if (!vivo) return;
      setCargando(false);
      if (r.tipo === 'error') {
        setError(r.motivo);
        setV(null);
        return;
      }
      setError('');
      setV({ resumen: r.datos, lista: filtrar(r.datos.preguntas, filtro), siguiente: r.datos.siguiente, muestra: r.tipo === 'muestra' });
    });
    return () => {
      vivo = false;
    };
  }, [filtro, vuelta]);

  // tras «Ver más», el foco va a la primera pregunta nueva (teclado y lectores de pantalla)
  useEffect(() => {
    if (nuevas.current === null) return;
    const li = lista.current?.children[nuevas.current] as HTMLElement | undefined;
    nuevas.current = null;
    li?.focus();
  }, [v]);

  const otraVez = () => setVuelta((n) => n + 1);

  async function verMas() {
    if (!v?.siguiente || mas.cargando) return;
    setMas({ cargando: true, error: '' });
    const r = await leer(filtro, v.siguiente);
    if (r.tipo === 'error') {
      setMas({ cargando: false, error: r.motivo });
      return;
    }
    setMas({ cargando: false, error: '' });
    nuevas.current = v.lista.length;
    setV({ ...v, lista: [...v.lista, ...filtrar(r.datos.preguntas, filtro)], siguiente: r.datos.siguiente });
  }

  const pc = v?.resumen.por_cobertura ?? null;
  // el total general: `por_cobertura` no depende del filtro; sin él, `total` solo sirve con «Todas»
  const general = sumaCobertura(pc) ?? (v && filtro === 'todas' ? v.resumen.total : null);
  const pestanas: readonly (readonly [Filtro, string])[] = [
    ...ORDEN.map((c) => [c, pc ? `${NOMBRE[c]} (${pc[c]})` : NOMBRE[c]] as const),
    ['todas', general !== null ? `Todas (${general})` : 'Todas'] as const,
  ];

  return (
    <div className="stack">
      <div className="adm-acciones">
        <span className="sp" />
        <Boton tam="sm" v="ghost" ico={RefreshCw} onClick={otraVez} aria-busy={cargando}>Actualizar</Boton>
      </div>
      {!v && !error ? (
        <p className="sub" role="status">Leyendo…</p>
      ) : !v ? (
        <div className="adm-vacio">
          <Err>{error}</Err>
          <Boton tam="sm" ico={RefreshCw} onClick={otraVez}>Intentar otra vez</Boton>
        </div>
      ) : (
        <div className={`stack${cargando ? ' adm-cargando' : ''}`} aria-busy={cargando}>
          {v.muestra && <p className="sm sec">Muestra local: no hay API detrás de esta página.</p>}
          <Tarjeta eb="Pregúntale a la clase" titulo={general !== null ? `${general} ${general === 1 ? 'pregunta' : 'preguntas'}` : 'Lo que preguntan'}>
            <p className="sm sec">
              {pc ? 'De los últimos 30 días. ' : ''}Se guardan sin el nombre de quien pregunta. El texto lo escribió la gente: léelo como viene.
            </p>
            {pc && (
              <ul className="pqa-cob">
                {ORDEN.map((c) => (
                  <li key={c} className={c === 'ninguna' ? 'on' : undefined}>
                    <b className="pqa-n">{pc[c]}</b>
                    <span className="sm">{NOMBRE[c]}</span>
                  </li>
                ))}
              </ul>
            )}
          </Tarjeta>

          <section className="stack8" aria-labelledby="pqa-t">
            <h2 className="h3" id="pqa-t">Las preguntas</h2>
            <Pestanas items={pestanas} valor={filtro} cambia={setFiltro} etiqueta="Filtrar por cobertura" />
            {v.lista.length ? (
              <ol className="pqa-lista" ref={lista}>
                {v.lista.map((p, i) => (
                  <li key={i} tabIndex={-1}>
                    <p className="pqa-texto">{p.texto}</p>
                    <div className="row wrap pqa-meta">
                      <Insignia tono={TONO[p.cobertura] ?? 'neutral'}>{nombreCobertura(p.cobertura)}</Insignia>
                      {p.dia && <span className="sm sec">{diaTxt(p.dia)}</span>}
                      {p.clases.length > 0 && <span className="sm sec">Clases: {p.clases.join(' · ')}</span>}
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="sm sec">{filtro === 'todas' ? 'Nadie ha preguntado nada todavía.' : 'No hay preguntas con este filtro todavía.'}</p>
            )}
            {mas.error && <Err>{mas.error}</Err>}
            {v.siguiente && (
              <div className="row wrap">
                <Boton tam="sm" v="secondary" onClick={() => void verMas()} disabled={mas.cargando} aria-busy={mas.cargando}>
                  {mas.cargando ? 'Cargando…' : mas.error ? 'Intentar otra vez' : 'Ver más'}
                </Boton>
                {/* si la página siguiente ya no sirve (422 `desde_invalido`), reintentar no ayuda: se vuelve a empezar */}
                {mas.error && !mas.cargando && <Boton tam="sm" v="ghost" ico={RefreshCw} onClick={otraVez}>Cargar desde el principio</Boton>}
              </div>
            )}
          </section>

          {v.resumen.por_clase.length > 0 && <PorClases v={v} filtro={filtro} />}
        </div>
      )}
    </div>
  );
}

function PorClases({ v, filtro }: { v: Vista; filtro: Filtro }) {
  const top = v.resumen.por_clase.slice(0, 10);
  const max = Math.max(1, ...top.map((c) => c.veces));
  return (
    <Tarjeta eb="De dónde salen las respuestas" titulo="Las clases que más salen">
      {/* `por_clase` respeta el filtro: se dice de cuáles preguntas es */}
      <p className="sm sec" style={{ marginBottom: 12 }}>
        {filtro === 'todas' ? 'De todas las preguntas.' : `Solo de las preguntas «${NOMBRE[filtro]}».`}
      </p>
      <ul className="ll-cnt">
        {top.map((c) => (
          <li key={c.leccion_id || c.titulo}>
            <span className="ll-cnt-t"><b>{c.titulo}</b><span className="sm sec">{c.veces} {c.veces === 1 ? 'vez' : 'veces'}</span></span>
            <Barra valor={c.veces} max={max} etiqueta={`${c.titulo}: ${c.veces} veces`} />
          </li>
        ))}
      </ul>
      {v.resumen.por_clase.length > top.length && <p className="sm sec" style={{ marginTop: 12 }}>Y {v.resumen.por_clase.length - top.length} clases más.</p>}
    </Tarjeta>
  );
}
