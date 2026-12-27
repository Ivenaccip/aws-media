// Sección 5 · Herramientas: Central, Marketing y Automatizaciones. Las que todavía no tienen
// pantalla dicen «Próximamente» y no tienen botón (24 dic 2026).
import { ArrowUpRight, ExternalLink, Gift, Lock, RotateCcw, Search } from 'lucide-react';
import { useState } from 'react';

import { Llama } from '../components/Llama';
import { Boton, Insignia, Pestanas, Proximamente, Tip } from '../components/ui';
import { caminoDe, CATS, HERR, type Categoria } from '../data/contenido';
import { llano } from '../lib/ficha';
import { estadoHerr } from '../lib/herramientas';
import { useRoadmap } from '../lib/roadmap';
import { ve } from '../lib/router';
import { useOS } from '../state/store';

type Filtro = 'todas' | Categoria;
const FILTROS: readonly (readonly [Filtro, string])[] = [['todas', 'Todas'], ['Central', 'Central'], ['Marketing', 'Marketing'], ['Automatizaciones', 'Automatizaciones']];

/** `destaca`: herramienta que se resalta sobre el velo del recorrido (COI). */
export function Herramientas({ destaca }: { destaca?: string } = {}) {
  const { e, set } = useOS();
  const [q, setQ] = useState('');
  const [f, setF] = useState<Filtro>('todas');
  const vis = e.plan === 'visitante';
  const h = e.armado ? e.hechos : 0;
  const { r } = useRoadmap(caminoDe(e.camino).id);
  const PASOS = r.tipo === 'listo' ? r.pasos : [];
  /** El primer paso del roadmap que abre el COI (el del regalo). */
  const conCoi = PASOS.findIndex((p) => p.h === 'COI');
  const lista = HERR.filter((x) => (f === 'todas' || x.cat === f) && (!q.trim() || llano(x.t + ' ' + x.d).includes(llano(q.trim()))));
  /** Paso del roadmap que usa la herramienta (el primero pendiente). */
  const pasoDe = (t: string) => {
    const i = PASOS.findIndex((p, j) => p.h === t && j >= h);
    return i >= 0 && e.armado ? i : -1;
  };

  return (
    <>
      <div className="cab">
        <p className="eb go">Herramientas · Irremplazables OS</p>
        <h1 className="h1">Todo lo que puedes crear</h1>
        <p className="sub">Empieza por lo central. Las marcadas con tu paso son las que usarás pronto en tu roadmap.</p>
      </div>

      {e.armado && !vis && !e.cerrados['herr'] && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={Gift} cierra={() => set({ cerrados: { ...e.cerrados, herr: true } })}>
            <b>COI ya es tuyo.</b> Lo desbloqueaste al terminar tu ficha. {conCoi >= 0 ? `Lo usas en el paso ${conCoi + 1} de tu roadmap.` : 'Empieza por ahí.'}
          </Tip>
        </div>
      )}

      <div className="row wrap" style={{ gap: 16 }}>
        <div className="in-w chico sp" style={{ minWidth: 260 }}>
          <span className="ii"><Search size={20} aria-hidden /></span>
          <label className="oculto" htmlFor="hq">Buscar una herramienta</label>
          <input id="hq" className="in ico" type="text" value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Buscar una herramienta" autoComplete="off" />
        </div>
        <Pestanas items={FILTROS} valor={f} cambia={setF} etiqueta="Categoría" />
      </div>

      {lista.length === 0 && (
        <div className="card vacio" style={{ marginTop: 24 }}>
          <Llama pose="busca" alto={180} alt="La llama busca con una lupa" />
          <h2>No hay herramientas con ese nombre.</h2>
          <p>Prueba con «imagen», «publicaciones» o «COI», o quita el filtro para ver todas.</p>
          <Boton ico={RotateCcw} onClick={() => { setQ(''); setF('todas'); }}>Ver todas</Boton>
        </div>
      )}

      {CATS.map((c) => {
        const items = lista.filter((x) => x.cat === c);
        if (!items.length) return null;
        return (
          <section key={c} className="grupo">
            <div className="row">
              <h2 className="h3">{c}</h2>
              <span className="cap">{items.length} {items.length === 1 ? 'herramienta' : 'herramientas'}</span>
            </div>
            <div className="gr3">
              {items.map((x) => {
                const p = pasoDe(x.t);
                const coiTuyo = x.premio && e.armado;
                const st = estadoHerr(x, { visitante: vis, armado: e.armado });
                const pronto = st.tipo === 'pronto';
                const bloqueada = st.tipo === 'bloqueada';
                return (
                  <article key={x.t} className={`tool${p >= 0 && p < h + 4 ? ' usa' : ''}${bloqueada || pronto ? ' soon' : ''}${destaca === x.t ? ' foco' : ''}`}>
                    <div className="row">
                      <span className="ti"><x.ico size={26} aria-hidden /></span>
                      <span className="sp" />
                      {coiTuyo && <Insignia tono="brand" ico={Gift}>Tu premio</Insignia>}
                      {!coiTuyo && p >= 0 && <Insignia tono="soft">Paso {p + 1} de tu roadmap</Insignia>}
                    </div>
                    <h3 className="h4">{x.t}</h3>
                    <p className="sm sec">{x.d}</p>
                    {x.nota && (
                      <div className="pie2">
                        <Insignia tono="line" ico={ExternalLink}>{x.nota}</Insignia>
                      </div>
                    )}
                    <div className="pie2">
                      {pronto ? (
                        <Proximamente />
                      ) : st.tipo === 'pagina' ? (
                        <Boton tam="sm" icoDer={ExternalLink} href={st.url}>Abrir</Boton>
                      ) : st.tipo === 'bloqueada' ? (
                        <span className="cap row" style={{ gap: 6 }}>
                          <Lock size={14} aria-hidden />
                          {st.motivo}
                        </span>
                      ) : (
                        <Boton tam="sm" icoDer={ArrowUpRight} onClick={() => ve(st.ruta)}>Abrir</Boton>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        );
      })}

    </>
  );
}
