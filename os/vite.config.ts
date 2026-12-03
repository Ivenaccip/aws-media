// Irremplazables OS v4 — app aparte de web/ (ver docs/os-v4/FASES.md).
// Una sola página con router por hash (#/perfil, #/roadmap…): se puede servir
// desde cualquier carpeta estática sin reglas de reescritura.
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  base: './',
  plugins: [react()],
  server: { port: 5180 },
  build: { outDir: 'dist', emptyOutDir: true },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
