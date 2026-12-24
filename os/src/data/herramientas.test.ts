import { describe, expect, it } from 'vitest';

import { HERR, REFERIDOS, WHATSAPP } from './contenido';

describe('herramientas', () => {
  it('las 6 sin pantalla no tienen «Abrir» (dicen «Próximamente»)', () => {
    expect(HERR.filter((x) => !x.abre).map((x) => x.t)).toEqual([
      'Agenda tus publicaciones', 'Investiga tu competencia', 'Ver mis métricas', 'Publicaciones automáticas', 'Constructor', 'Asistente',
    ]);
  });

  it('las que sí abren son COI, la Biblioteca y Pregúntale a la clase', () => {
    expect(HERR.filter((x) => x.abre).map((x) => x.abre)).toEqual(['coi', 'biblioteca', 'pregunta']);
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
