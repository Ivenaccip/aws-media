// Panel de escenarios (solo para revisar la demo): salta a cualquier pantalla
// y cambia plan, avance y caso sin pasar por todo el flujo. Se oculta con
// ?demo=0 en la URL.
//
// Solo lo ve el grupo `admin` de Cognito, o la muestra en local: con el OS real, lo que cambia
// (armado, pasos hechos) se sube al API como avance de esa persona (OS·44), y un miembro no debe
// poder marcarse pasos. Cuando no hay cómo saberlo (el API no responde), no se pinta.
import { RotateCcw, SlidersHorizontal, X } from 'lucide-react';
import { useEffect, useState } from 'react';

import { CAMINO_INICIAL } from '../data/contenido';
import { deduce, EJ } from '../lib/ficha';
import { PUERTA, RUTAS, ve, type Ruta } from '../lib/router';
import { esAdminDeSesion, modo, veEscenarios } from '../lib/sesion';
import { desdeTexto, useOS, type Caso, type Plan } from '../state/store';

const AVANCES: readonly (readonly [string, number | null])[] = [['Sin roadmap', null], ['Primer día', 0], ['3 pasos', 3], ['8 pasos', 8], ['Terminada', 16]];

export function Escenarios({ ruta }: { ruta: Ruta }) {
  const { e, set, reinicia, avisa } = useOS();
  const [abierto, setAbierto] = useState(false);
  const [permitido, setPermitido] = useState(false);

  // se revisa al abrir o cerrar sesión: el grupo viene en el token de quien entró
  useEffect(() => {
    let vivo = true;
    void modo().then((m) => {
      if (vivo) setPermitido(veEscenarios(m, esAdminDeSesion()));
    });
    return () => {
      vivo = false;
    };
  }, [e.sesion, e.correo]);

  if (!permitido || new URLSearchParams(window.location.search).get('demo') === '0') return null;

  // Para saltar a inicio/roadmap con una ficha completa de ejemplo.
  const conDatos = () => {
    if (e.texto && e.nivel) return {};
    const d = deduce(EJ);
    return { ...desdeTexto(EJ), para: d.para, nivel: d.nivel, busca: d.busca, camino: CAMINO_INICIAL };
  };
  const avance = (n: number | null) => set(n === null ? { armado: false, hechos: 0 } : { ...conDatos(), armado: true, hechos: n });
  const grupos = [...new Set(RUTAS.map((r) => r.grupo))];

  if (!abierto) {
    return (
      <button type="button" className="esc-b" onClick={() => setAbierto(true)} aria-label="Abrir escenarios de la demo">
        <SlidersHorizontal size={18} aria-hidden />
        <span>Escenarios</span>
      </button>
    );
  }
  return (
    <aside className="esc" aria-label="Escenarios de la demo">
      <div className="row">
        <b>Escenarios de la demo</b>
        <span className="sp" />
        <button type="button" className="cerrar" aria-label="Cerrar escenarios" onClick={() => setAbierto(false)}>
          <X size={18} aria-hidden />
        </button>
      </div>
      <label className="esc-l">
        <span className="eb">Pantalla</span>
        <select
          value={ruta}
          onChange={(ev) => {
            const r = ev.target.value as Ruta;
            if (!PUERTA.includes(r)) set({ sesion: true }); // saltar adentro abre la sesión
            ve(r);
          }}
        >
          {grupos.map((g) => (
            <optgroup key={g} label={g}>
              {RUTAS.filter((r) => r.grupo === g).map((r) => (
                <option key={r.id} value={r.id}>{r.t}</option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <div className="esc-l">
        <span className="eb">Plan (sección 11)</span>
        <div className="esc-o">
          {(['mensual', 'anual', 'visitante'] as Plan[]).map((p) => (
            <button key={p} type="button" aria-pressed={e.plan === p} onClick={() => set({ plan: p })}>
              {p === 'visitante' ? 'Sin conectar' : p[0]!.toUpperCase() + p.slice(1)}
            </button>
          ))}
        </div>
      </div>
      <div className="esc-l">
        <span className="eb">Avance de la temporada</span>
        <div className="esc-o">
          {AVANCES.map(([t, n]) => (
            <button key={t} type="button" aria-pressed={n === null ? !e.armado : e.armado && e.hechos === n} onClick={() => avance(n)}>{t}</button>
          ))}
        </div>
      </div>
      <div className="esc-l">
        <span className="eb">Caso</span>
        <div className="esc-o">
          {([['normal', 'Normal'], ['enfria', 'Se enfría'], ['sinia', 'La IA no contesta']] as [Caso, string][]).map(([c, t]) => (
            <button key={c} type="button" aria-pressed={e.caso === c} onClick={() => set({ caso: c })}>{t}</button>
          ))}
        </div>
      </div>
      <button type="button" className="tx" onClick={() => { reinicia(); ve('entrar'); avisa('Empezamos de cero.'); }}>
        <RotateCcw size={14} aria-hidden style={{ display: 'inline', marginRight: 6, verticalAlign: -2 }} />Empezar de cero
      </button>
    </aside>
  );
}
