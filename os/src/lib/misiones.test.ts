import { describe, expect, it } from 'vitest';

import { WHATSAPP } from '../data/contenido';
import { INICIAL, type Estado } from '../state/store';
import { misiones } from './misiones';

const est = (p: Partial<Estado> = {}): Estado => ({ ...INICIAL, plan: 'mensual', ...p });
const ok = (e: Estado) => Object.fromEntries(misiones(e, undefined, new Date('2026-12-24T12:00:00Z'), undefined).map((m) => [m.k, m.ok]));

describe('misiones de Inicio', () => {
  it('con los 16 pasos hechos, las que no salen de datos reales siguen sin marcar', () => {
    expect(ok(est({ armado: true, hechos: 16 }))).toEqual({
      conecta: true, roadmap: true, paso1: true, presenta: false, whats: false, sesion: false, beneficio: false,
    });
  });

  it('presentarte, el canal, la sesión y el beneficio se marcan cuando picas su botón', () => {
    const e = est({ armado: true, hechos: 3, misiones: { presenta: true, whats: true, sesion: true, beneficio: true } });
    expect(ok(e)).toMatchObject({ presenta: true, whats: true, sesion: true, beneficio: true });
  });

  it('las de datos reales no se marcan con un clic viejo', () => {
    const e = est({ plan: 'visitante', armado: false, hechos: 0, misiones: { conecta: true, roadmap: true, paso1: true } });
    expect(ok(e)).toMatchObject({ conecta: false, roadmap: false, paso1: false });
  });

  it('la del canal abre el WhatsApp de la comunidad y no un aviso', () => {
    const wa = misiones(est(), undefined, new Date(), undefined).find((m) => m.k === 'whats')!;
    expect(wa).toMatchObject({ url: WHATSAPP, sola: false });
    expect(wa.go).toBeUndefined();
    expect(WHATSAPP).toMatch(/^https:\/\/chat\.whatsapp\.com\//);
  });

  it('ninguna tarea dice tus puntos ni tu actividad, que el OS no ve', () => {
    for (const m of misiones(est(), undefined, new Date(), undefined)) expect(m.d).not.toMatch(/puntos|actividad/);
  });
});
