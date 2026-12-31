import { describe, expect, it } from 'vitest';

import { estadoHerr, SIN_CUENTA } from '../lib/herramientas';
import { HERR, INVITA, REFERIDOS, WHATSAPP } from './contenido';

describe('herramientas', () => {
  it('las 6 sin pantalla no tienen «Abrir» (dicen «Próximamente»)', () => {
    expect(HERR.filter((x) => !x.abre && !x.pagina).map((x) => x.t)).toEqual([
      'Agenda tus publicaciones', 'Investiga tu competencia', 'Ver mis métricas', 'Publicaciones automáticas', 'Constructor', 'Asistente',
    ]);
  });

  it('las que sí abren son COI, la Biblioteca y Pregúntale a la clase', () => {
    expect(HERR.filter((x) => x.abre).map((x) => x.abre)).toEqual(['coi', 'biblioteca', 'pregunta']);
  });

  it('el diccionario abre su página pública, también sin cuenta', () => {
    const d = HERR.find((x) => x.t === 'Diccionario de la IA')!;
    for (const visitante of [true, false]) expect(estadoHerr(d, { visitante })).toEqual({ tipo: 'pagina', url: '/temario' });
  });

  it('ninguna dice «Modo prueba»', () => {
    expect(HERR.some((x) => x.nota === 'Modo prueba')).toBe(false);
  });
});

describe('ligas que dio el dueño', () => {
  it('«Invita y gana» abre los referidos de Skool y el canal es de WhatsApp', () => {
    expect(REFERIDOS).toBe('https://www.skool.com/settings?t=referrals');
    expect(new URL(WHATSAPP).hostname).toBe('chat.whatsapp.com');
  });
});

describe('estadoHerr (los bloqueos de Herramientas e Inicio)', () => {
  const coi = HERR.find((x) => x.abre === 'coi')!;
  const bib = HERR.find((x) => x.abre === 'biblioteca')!;
  const pronto = HERR.find((x) => !x.abre && !x.pagina)!;
  it('COI abre siempre: con cuenta en el OS y sin cuenta en su página pública', () => {
    expect(estadoHerr(coi, { visitante: false })).toEqual({ tipo: 'abre', ruta: 'coi' });
    expect(estadoHerr(coi, { visitante: true })).toEqual({ tipo: 'pagina', url: '/coi' });
  });
  it('lo demás pide cuenta, y lo que no tiene pantalla es Próximamente', () => {
    expect(estadoHerr(bib, { visitante: true })).toEqual({ tipo: 'bloqueada', motivo: SIN_CUENTA });
    expect(estadoHerr(bib, { visitante: false })).toEqual({ tipo: 'abre', ruta: 'biblioteca' });
    expect(estadoHerr(pronto, { visitante: false })).toEqual({ tipo: 'pronto' });
  });
  it('Inicio enseña las 4 centrales con su texto corto', () => {
    expect(HERR.filter((x) => x.cat === 'Central').map((x) => x.corta)).toEqual([
      'Arma un prompt en segundos', 'Listos para copiar y usar', 'Te responde con la clase y el minuto', 'Las palabras técnicas, fáciles',
    ]);
    expect(INVITA).toMatch(/50% de la mensualidad/);
  });
});
