// La llama. Las ilustraciones viven en src/assets/llama/ como llama-<pose>.webp
// (o .png/.svg) y aparecen solas en todas las pantallas; si falta un archivo,
// se dibuja el marcador. La tabla de qué pose sale dónde está en LEEME.md.
// Para los círculos chicos se usa llama-cara-<pose> y, si no hay, llama-cara.
// Si una imagen no carga (por ejemplo, el servidor se apagó), sale el marcador
// en lugar del ícono de imagen rota.
import { useState } from 'react';

export type Pose = 'saluda' | 'senala' | 'arma' | 'celebra' | 'explica' | 'agenda' | 'busca' | 'trabaja' | 'animo' | 'ups';

const POSE: Record<Pose, string> = {
  saluda: 'saluda',
  senala: 'señala',
  arma: 'arma el mapa',
  celebra: 'celebra',
  explica: 'explica',
  agenda: 'tu temporada',
  busca: 'busca',
  trabaja: 'trabaja',
  animo: 'te anima',
  ups: 'ups',
};

const ARCHIVOS = import.meta.glob<string>('../assets/llama/*.{png,webp,svg}', { eager: true, import: 'default' });
const IMAGENES: Record<string, string> = Object.fromEntries(
  Object.entries(ARCHIVOS).map(([ruta, url]) => [(ruta.split('/').pop() ?? '').replace(/\.\w+$/, '').toLowerCase(), url]),
);

export function Llama({ pose, alto = 240, ancho, cara, oscura, alt = '' }: { pose: Pose; alto?: number; ancho?: number; cara?: boolean; oscura?: boolean; alt?: string }) {
  const [rota, setRota] = useState<string | null>(null);
  const cuerpo = IMAGENES[`llama-${pose}`];
  if (cara) {
    // la cara: su archivo propio; si no hay, la ilustración completa recortada
    const c = IMAGENES[`llama-cara-${pose}`] ?? IMAGENES['llama-cara'];
    const src = c ?? cuerpo;
    if (src && src !== rota) {
      return (
        <span className={`llama-c${c ? '' : ' recorta'}`} style={{ width: alto, height: alto }}>
          <img src={src} alt={alt} onError={() => setRota(src)} />
        </span>
      );
    }
  } else if (cuerpo && cuerpo !== rota) {
    return <img className={`llama${oscura ? ' oscura' : ''}`} src={cuerpo} alt={alt} style={{ height: alto, width: ancho ?? 'auto' }} onError={() => setRota(cuerpo)} />;
  }
  return (
    <span
      className={`llama-ph${cara ? ' cara' : ''}${oscura ? ' oscura' : ''}`}
      style={{ height: alto, width: ancho ?? (cara ? alto : Math.round(alto * 0.78)) }}
      role={alt ? 'img' : undefined}
      aria-label={alt || undefined}
      aria-hidden={alt ? undefined : true}
      data-pose={pose}
    >
      {!cara && alto >= 120 && <span className="llama-t">Llama · {POSE[pose]}</span>}
      <svg viewBox="0 0 120 140" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {/* orejas */}
        <path d="M44 34 L38 8 Q37 3 42 5 L54 26" />
        <path d="M76 34 L82 8 Q83 3 78 5 L66 26" />
        {/* cabeza y hocico */}
        <path d="M36 52 Q36 26 60 26 Q84 26 84 52 L84 70 Q84 92 60 92 Q36 92 36 70 Z" fill="currentColor" fillOpacity=".08" />
        <path d="M46 72 Q60 64 74 72 Q74 86 60 86 Q46 86 46 72 Z" fill="currentColor" fillOpacity=".12" />
        <circle cx="49" cy="52" r="3.5" fill="currentColor" stroke="none" />
        <circle cx="71" cy="52" r="3.5" fill="currentColor" stroke="none" />
        <path d="M56 76 Q60 79 64 76" />
        {/* lana del copete */}
        <path d="M48 30 Q52 22 58 28 Q62 20 68 28 Q74 24 74 32" />
        {/* cuello */}
        {!cara && <path d="M44 90 L42 136 M76 90 L78 136" />}
        {!cara && pose === 'saluda' && <path d="M78 112 Q98 104 106 84" />}
        {!cara && pose === 'senala' && <path d="M78 112 L112 104" />}
        {!cara && pose === 'celebra' && <path d="M42 110 Q22 98 18 78 M78 110 Q98 98 102 78" />}
        {!cara && (pose === 'arma' || pose === 'agenda' || pose === 'trabaja') && <path d="M78 114 L100 116 L100 130 L86 130 Z" fill="currentColor" fillOpacity=".15" />}
        {!cara && (pose === 'busca' || pose === 'ups') && <path d="M78 112 Q92 100 82 86" />}
        {!cara && (pose === 'explica' || pose === 'animo') && <path d="M42 112 Q24 100 26 82" />}
      </svg>
    </span>
  );
}
