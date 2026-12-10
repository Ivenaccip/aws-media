import { describe, expect, it } from 'vitest';

import { muestraComunicacion } from '../../data/muestraComunicacion';
import { interpretar } from './api';
import { prendidas, resumenSecuencia, rutaDetalle, rutaLista, trozos, type ListaAutomatizaciones, type Secuencia } from './comunicacion';

describe('Comunicación', () => {
  it('marca las variables de StickyHive dentro de un mensaje', () => {
    expect(trozos('Hola {{member.first_name}}, bienvenido a {{ community.name }}.')).toEqual([
      { tipo: 'texto', texto: 'Hola ' },
      { tipo: 'variable', variable: 'member.first_name', texto: 'nombre' },
      { tipo: 'texto', texto: ', bienvenido a ' },
      { tipo: 'variable', variable: 'community.name', texto: 'comunidad' },
      { tipo: 'texto', texto: '.' },
    ]);
    // una variable que no conocemos sale tal cual, y un texto sin variables queda entero
    expect(trozos('{{member.level}}')).toEqual([{ tipo: 'variable', variable: 'member.level', texto: 'member.level' }]);
    expect(trozos('Sin variables')).toEqual([{ tipo: 'texto', texto: 'Sin variables' }]);
  });

  it('resume una secuencia sin inventar números', () => {
    const s: Secuencia = {
      id: 'x',
      nombre: 'n',
      descripcion: null,
      prendida: true,
      entrada: '',
      condiciones: [],
      salida: [],
      limite_diario: 50,
      pasos_total: 1,
      en_curso: null,
      actualizada: null,
    };
    expect(resumenSecuencia(s)).toBe('1 paso · 0 en curso · entran hasta 50 al día');
    expect(resumenSecuencia({ ...s, pasos_total: null, limite_diario: null, en_curso: 4 })).toBe('4 en curso');
  });

  it('cuenta las automatizaciones prendidas de todos los disparadores', () => {
    const l = muestraComunicacion.lista('automatizaciones') as ListaAutomatizaciones;
    expect(prendidas(l.disparadores)).toEqual({ prendidas: 3, total: 4 });
    expect(prendidas([])).toEqual({ prendidas: 0, total: 0 });
  });

  it('las rutas cuelgan del panel y escapan el id', () => {
    expect(rutaLista('mensajes')).toBe('/api/admin/panel/comunicacion/mensajes');
    expect(rutaDetalle('automatizaciones', 'a/b')).toBe('/api/admin/panel/comunicacion/automatizaciones/a%2Fb');
  });

  it('un 404 con código es error del panel, no la muestra', () => {
    const r = interpretar(404, { detail: { codigo: 'no_existe', texto: 'StickyHive ya no tiene eso.' } }, 'muestra');
    expect(r).toEqual({ tipo: 'error', motivo: 'StickyHive ya no tiene eso.' });
    expect(interpretar(404, null, 'muestra').tipo).toBe('muestra');
  });
});
