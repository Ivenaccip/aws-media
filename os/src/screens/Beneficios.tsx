// Sección 5/11 · Beneficios: distingue lo de todos los planes de lo del plan
// anual. Mensual ve el anuncio del anual; anual, sin anuncio y todo abierto.
import { ArrowRight, BadgeCheck, CalendarDays, ExternalLink, Lightbulb, Lock, Star } from 'lucide-react';
import { useState } from 'react';

import { Boton, Insignia, Pestanas, Tip } from '../components/ui';
import { BEN, OFERTA, SKOOL } from '../data/contenido';
import { useOS } from '../state/store';

type Filtro = 'todos' | 'tuyos' | 'anual';

export function Beneficios() {
  const { e, set, avisa } = useOS();
  const [f, setF] = useState<Filtro>('todos');
  const anual = e.plan === 'anual';
  const vis = e.plan === 'visitante';
  const FILTROS: readonly (readonly [Filtro, string])[] = [['todos', 'Todos'], ['tuyos', anual ? 'Abiertos para ti' : 'De tu plan'], ['anual', 'Plan anual']];
  const lista = BEN.filter((b) => f === 'todos' || (f === 'anual' ? b.tipo === 'anual' : anual || b.tipo === 'todos'));
  const conPrecio = Boolean(OFERTA.precioAnual && OFERTA.precio12);
  // sin portapapeles (http, permisos) el código sale en el aviso para copiarlo a mano
  const copia = (codigo: string) => {
    const c = typeof navigator !== 'undefined' ? navigator.clipboard : undefined;
    if (!c) return avisa(`Tu código es ${codigo}.`);
    c.writeText(codigo).then(
      () => avisa(`Copiaste el código ${codigo}.`),
      () => avisa(`Tu código es ${codigo}.`),
    );
  };

  return (
    <>
      <div className="cab">
        <p className="eb go">Beneficios</p>
        <h1 className="h1">Descuentos y recursos para lo que construyes</h1>
        <p className="sub">Los que usa tu roadmap salen marcados. Los que dicen «Plan anual» se abren con ese plan.</p>
      </div>

      {e.plan === 'mensual' && (
        <section className="vende" aria-label="Plan anual">
          <div className="sp" style={{ minWidth: 260 }}>
            <p className="eb inv">Tu plan es mensual</p>
            <p className="vende-t">{OFERTA.titulo} con el plan anual</p>
            <p className="sm" style={{ color: 'var(--text-on-inverse-muted)' }}>
              Incluye el Club Anual Irremplazable y quita los anuncios. Garantía de 7 días.
            </p>
          </div>
          <div className="vende-p">
            {conPrecio && (
              <>
                <p className="vende-n">{OFERTA.precioAnual}</p>
                <p className="sm" style={{ color: 'var(--text-on-inverse-muted)', margin: '6px 0 14px' }}>al año, en lugar de {OFERTA.precio12} pagando mes a mes</p>
              </>
            )}
            <Boton v="primary" icoDer={ArrowRight} href={SKOOL}>Ver plan anual</Boton>
          </div>
        </section>
      )}
      {anual && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={BadgeCheck}><b>Tu plan es anual.</b> Todo está abierto para ti, incluido el Club Anual Irremplazable.</Tip>
        </div>
      )}
      {!e.cerrados['ben'] && !vis && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={Lightbulb} cierra={() => set({ cerrados: { ...e.cerrados, ben: true } })}>
            <b>Cómo se usan.</b> Copia el código, abre el beneficio y pégalo en el sitio del socio.
          </Tip>
        </div>
      )}

      <Pestanas items={FILTROS} valor={f} cambia={setF} etiqueta="Filtrar beneficios" />

      <div className="gr3" style={{ marginTop: 16 }}>
        {lista.map((b) => {
          const cerrado = vis || (b.tipo === 'anual' && !anual);
          return (
            <article key={b.t} className={`ben${cerrado ? ' cerr' : ''}${b.tipo === 'anual' ? ' es-anual' : ''}`}>
              <div className="row">
                <span className="eb">{b.k}</span>
                <span className="sp" />
                {b.tipo === 'anual' ? (
                  <Insignia tono={anual ? 'brand' : 'neutral'} ico={cerrado ? Lock : Star}>Plan anual</Insignia>
                ) : (
                  <Insignia tono="line">Todos los planes</Insignia>
                )}
              </div>
              <h3 className="h4">{b.t}</h3>
              <p className="mm">{b.m}</p>
              <p className="sm sec">{b.d}</p>
              <div className="pie2">
                {b.codigo && !cerrado && (
                  <span className="cap">
                    Código <b>{b.codigo}</b>{' '}
                    <button type="button" className="tx" onClick={() => copia(b.codigo!)} aria-label={`Copiar el código ${b.codigo}`}>
                      Copiar
                    </button>
                  </span>
                )}
                {cerrado && <span className="cap">Con el plan anual</span>}
                {b.sem && e.armado && <Insignia tono="soft" ico={CalendarDays}>Lo usas en la semana {b.sem}</Insignia>}
              </div>
              <div>
                {vis ? (
                  <Boton tam="sm" icoDer={ExternalLink} href={SKOOL}>Unirme para abrirlo</Boton>
                ) : cerrado ? (
                  <Boton tam="sm" icoDer={ArrowRight} href={SKOOL}>Ábrelo con el plan anual</Boton>
                ) : b.url ? (
                  <Boton v="inverse" tam="sm" icoDer={ExternalLink} href={b.url}>
                    {b.k === 'Software' ? 'Ver el catálogo' : 'Abrir beneficio'}
                  </Boton>
                ) : null}
              </div>
            </article>
          );
        })}
      </div>
    </>
  );
}
