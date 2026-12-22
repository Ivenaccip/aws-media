import { describe, expect, it } from 'vitest';

import { fotoValida } from './foto';

describe('fotoValida', () => {
  it('acepta el JPEG que manda el buscador', () => {
    expect(fotoValida('data:image/jpeg;base64,/9j/4AAQ==')).toBe('data:image/jpeg;base64,/9j/4AAQ==');
  });
  it('lo demás se queda en iniciales', () => {
    for (const x of [undefined, null, '', 7, 'https://assets.skool.com/f/a/b.jpg', 'data:image/svg+xml;base64,PHN2Zz4=',
      'data:image/jpeg;base64,', 'data:image/jpeg;base64,abc" onerror="x', 'javascript:alert(1)']) {
      expect(fotoValida(x)).toBeNull();
    }
  });
});
