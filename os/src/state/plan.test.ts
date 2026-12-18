import { describe, expect, it } from 'vitest';

import { conPlan, INICIAL } from './store';

// El plan sale del export de Skool (GET /api/os/avance → plan): manda sobre el del navegador.
describe('conPlan', () => {
  const mensual = { ...INICIAL, plan: 'mensual' as const };

  it('el anual del API abre el plan anual', () => {
    expect(conPlan(mensual, { plan: 'anual' }).plan).toBe('anual');
  });

  it('el API también lo regresa a mensual', () => {
    expect(conPlan({ ...INICIAL, plan: 'anual' }, { plan: 'mensual' }).plan).toBe('mensual');
  });

  it('sin plan (API viejo o fila sin plan) se queda el que había, sin estado nuevo', () => {
    expect(conPlan(mensual, {})).toBe(mensual);
    expect(conPlan(mensual, { plan: null })).toBe(mensual);
    expect(conPlan(mensual, { plan: 'mensual' })).toBe(mensual);
  });
});
