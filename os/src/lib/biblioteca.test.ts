import { describe, expect, it } from 'vitest';

import { BIBLIOTECA_MUESTRA } from '../data/muestraBiblioteca';
import {
  alternar, caracteres, chips, etiquetaHueco, final, huecos, ligas, MAX_EN_LIGA, nombreDe, normal, porCategoria, porTexto, TODAS, trozos,
  vigentesDe, type Prompt,
} from './biblioteca';
import { interpretar } from './pregunta';

const p = (o: Partial<Prompt>): Prompt => ({
  id: 'casa-x', titulo: 'T', para_que: '', prompt: 'x', categoria: 'guion', etiquetas: [], lleva_a: null, skill: null, ...o,
});

const CASA = BIBLIOTECA_MUESTRA.casa;
const CATS = BIBLIOTECA_MUESTRA.categorias;

describe('buscar y filtrar', () => {
  it('busca sin acentos ni mayúsculas en título, para qué, etiquetas y texto', () => {
    expect(normal('Guión ÚNICO')).toBe('guion unico');
    expect(porTexto(CASA, 'GUION').map((x) => x.id)).toEqual(['casa-muestra-guion']);
    expect(porTexto(CASA, 'explícame')).toEqual([]);
    expect(porTexto(CASA, 'n8n').map((x) => x.id)).toEqual(['casa-muestra-feynman']); // etiqueta
    expect(porTexto(CASA, 'lente de 85').map((x) => x.id)).toEqual(['casa-muestra-retrato']); // el texto del prompt
    expect(porTexto(CASA, '   ')).toHaveLength(CASA.length);
  });

  it('filtra por categoría y «Todas» deja todo', () => {
    expect(porCategoria(CASA, TODAS)).toHaveLength(3);
    expect(porCategoria(CASA, 'imagen').map((x) => x.id)).toEqual(['casa-muestra-retrato']);
  });

  it('los filtros llevan su cuenta y esconden las categorías vacías, salvo la elegida', () => {
    expect(chips(CASA, CATS, TODAS).map((c) => `${c.nombre} ${c.n}`)).toEqual(['Todas 3', 'Aprender 1', 'Imagen 1', 'Guion y texto 1']);
    expect(chips(CASA, CATS, 'video').map((c) => c.clave)).toContain('video');
  });

  it('el nombre de la categoría sale de lo que manda el API', () => {
    expect(nombreDe(CATS, 'web')).toBe('Sitios web');
    expect(nombreDe(CATS, 'nueva')).toBe('nueva');
  });
});

describe('huecos', () => {
  const guion = p({ prompt: 'Guion para [PRODUCTO] a [PÚBLICO]. Otra vez [PRODUCTO].' });

  it('encuentra los huecos sin repetir y en orden', () => {
    expect(huecos(guion)).toEqual(['PRODUCTO', 'PÚBLICO']);
    expect(etiquetaHueco('PÚBLICO OBJETIVO')).toBe('Público objetivo');
  });

  it('un prompt con skill no tiene huecos: sus corchetes son parte del texto', () => {
    const conSkill = p({ prompt: 'Cita [CIFRA] y [TESTIMONIO REAL].', skill: '/sitios-web-mil-usd' });
    expect(huecos(conSkill)).toEqual([]);
    expect(trozos(conSkill, { CIFRA: '10' })).toEqual([{ txt: conSkill.prompt, hueco: null }]);
    expect(final(conSkill, { CIFRA: '10' })).toBe(conSkill.prompt);
  });

  it('lo llenado reemplaza cada aparición; lo vacío se queda entre corchetes', () => {
    expect(final(guion, { PRODUCTO: ' café ' })).toBe('Guion para café a [PÚBLICO]. Otra vez café.');
    expect(trozos(guion, { PRODUCTO: 'café' }).filter((t) => t.hueco !== null).map((t) => t.hueco)).toEqual([true, false, true]);
  });

  it('un corchete que cruza de línea no es hueco', () => {
    expect(huecos(p({ prompt: 'Lista [uno\ndos] y [TEMA]' }))).toEqual(['TEMA']);
  });
});

describe('ligas a ChatGPT y Claude', () => {
  it('llevan el prompt escrito en la dirección', () => {
    const l = ligas('Hola & adiós');
    expect(l?.chatgpt).toBe('https://chatgpt.com/?q=Hola%20%26%20adi%C3%B3s');
    expect(l?.claude).toBe('https://claude.ai/new?q=Hola%20%26%20adi%C3%B3s');
  });

  it('un prompt largo no cabe: hay que copiarlo', () => {
    expect(ligas('x'.repeat(MAX_EN_LIGA))).not.toBeNull();
    expect(ligas('x'.repeat(MAX_EN_LIGA + 1))).toBeNull();
  });

  it('cuenta los caracteres con separador de miles', () => {
    expect(caracteres('x'.repeat(12475))).toBe('12,475 caracteres');
  });
});

describe('fijados', () => {
  it('fija hasta 3, en orden, y quita el que ya estaba', () => {
    expect(alternar([], 'a')).toEqual(['a']);
    expect(alternar(['a', 'b'], 'c')).toEqual(['a', 'b', 'c']);
    expect(alternar(['a', 'b', 'c'], 'd')).toBeNull();
    expect(alternar(['a', 'b', 'c'], 'b')).toEqual(['a', 'c']);
  });

  it('un 409 «cambiaron» trae los vigentes en `extra`', () => {
    const r = interpretar(409, { detail: { codigo: 'cambiaron', texto: 'Tus fijados cambiaron.', fijados: ['casa-a'] } });
    expect(r).toEqual({ tipo: 'error', codigo: 'cambiaron', texto: 'Tus fijados cambiaron.', extra: { fijados: ['casa-a'] } });
    expect(r.tipo === 'error' && vigentesDe(r.extra)).toEqual(['casa-a']);
    expect(vigentesDe({ fijados: [1] })).toBeNull();
    expect(vigentesDe(undefined)).toBeNull();
  });

  it('guardar un «mío» responde 201: también es «ok»', () => {
    expect(interpretar(201, { prompt: { id: 'mio-0123456789ab' } })).toEqual({ tipo: 'ok', datos: { prompt: { id: 'mio-0123456789ab' } } });
  });
});
