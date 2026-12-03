// Sección 5/11 · Beneficios: distingue lo de todos los planes de lo del plan
// anual. Mensual ve el anuncio del anual; anual, sin anuncio y todo abierto.
import { ArrowRight, BadgeCheck, CalendarDays, ExternalLink, Lightbulb, Lock, Star } from 'lucide-react';
import { useState } from 'react';

import { Ayuda, Boton, Insignia, Pestanas, Tip } from '../components/ui';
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
              Incluye el Club Anual Irremplazable, abre Blotato y Namecheap y quita los anuncios. Garantía de 7 días.
            </p>
          </div>
          <div className="vende-p">
            <p className="vende-n">{OFERTA.precioAnual}</p>
            <p className="sm" style={{ color: 'var(--text-on-inverse-muted)', margin: '6px 0 14px' }}>al año, en lugar de {OFERTA.precio12} pagando mes a mes</p>
            <Boton v="primary" icoDer={ArrowRight} onClick={() => avisa('Aquí se abre el pago del plan anual en Skool.')}>Ver plan anual</Boton>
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
            <b>Cómo se usan.</b> Abre el beneficio y copia el código en el sitio del socio. «Hasta [fecha]» es el último día para usarlo.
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
                <span className="cap">{b.v}</span>
                {b.sem && e.armado && <Insignia tono="soft" ico={CalendarDays}>Lo usas en la semana {b.sem}</Insignia>}
              </div>
              <div>
                {vis ? (
                  <Boton tam="sm" icoDer={ExternalLink} href={SKOOL}>Unirme para abrirlo</Boton>
                ) : cerrado ? (
                  <Boton tam="sm" icoDer={ArrowRight} onClick={() => avisa('Aquí se abre el pago del plan anual en Skool.')}>Ábrelo con el plan anual</Boton>
                ) : (
                  <Boton v="inverse" tam="sm" icoDer={ExternalLink} onClick={() => avisa(`El enlace de ${b.t} lo pone el equipo.`)}>
                    {b.k === 'Software' ? 'Ver el catálogo' : 'Abrir beneficio'}
                  </Boton>
                )}
              </div>
            </article>
          );
        })}
      </div>
      <Ayuda>Descuentos, fechas y enlaces de muestra: los reales los entrega el equipo de cada socio.</Ayuda>
    </>
  );
}
