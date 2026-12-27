// /glosario · la entrada: el logo, «Diccionario de la IA» y, al terminar, el mapa.
//
// El dibujo son animaciones de glosario.css (.corre). Aquí van los tiempos: cuándo
// empieza, cuánto se queda el logo completo y cómo se va. Un toque o una tecla la salta.
'use strict';

// Quien vuelve de leer una palabra (/glosario/…), o con «atrás», ya la vio: entra directo.
const yaEntro = () => performance.getEntriesByType('navigation')[0]?.type === 'back_forward'
  || document.referrer.startsWith(`${location.origin}/glosario/`);

const entrar = async ({preparar, empezar}) => {
  const DIBUJO = 1200, COMPLETO = 1250;          // ms: dibujarse, y quedarse a la vista
  const cortina = document.getElementById('entrada'), logo = cortina.querySelector('.logo');
  if (yaEntro()) { cortina.remove(); preparar(); empezar(); return; }
  const quieto = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const esperar = ms => new Promise(r => setTimeout(r, ms));
  const salto = new Promise(r => { for (const que of ['pointerdown', 'keydown']) addEventListener(que, r, {once: true}); });

  // El logo y las letras primero, para que nada aparezca a medias; si tardan, se sigue.
  const letras = ['500 12px "JetBrains Mono"', '700 16px "Plus Jakarta Sans"'].map(f => document.fonts.load(f));
  const cosas = Promise.allSettled([logo.querySelector('img').decode(), ...letras]);
  await Promise.race([cosas, esperar(2500), salto]);
  cortina.classList.add('corre');
  await Promise.race([esperar(quieto ? 100 : DIBUJO), salto]);
  // El mapa se calcula aquí, con el logo ya quieto: así el cálculo no traba el dibujo.
  preparar();
  await Promise.race([esperar(COMPLETO), salto]);

  const lugar = document.querySelector('#marca .en-oscuro').getBoundingClientRect();
  const vuela = !quieto && lugar.width > 0 && !('familia' in document.body.dataset);
  cortina.classList.toggle('vuela', vuela);
  cortina.classList.add('sale');
  if (quieto) empezar();
  else {
    const irse = {duration: 700, easing: 'ease', fill: 'forwards'}, aqui = logo.getBoundingClientRect();
    const finales = [cortina.querySelector('.telon').animate({opacity: 0}, irse)];
    cortina.querySelector('p').animate({opacity: 0}, {...irse, duration: 250});
    cortina.querySelector('.hilo').animate({opacity: [1, 1, 0]}, {...irse, duration: 450});
    // las bolitas se juntan donde va a nacer el mapa
    for (const b of cortina.querySelectorAll('.hilo i')) {
      const r = b.getBoundingClientRect();
      b.animate({transform: ['none', `translate(${innerWidth / 2 - r.x - r.width / 2}px,${innerHeight / 2 - r.y - r.height / 2}px) scale(.4)`]}, {...irse, duration: 450, easing: 'cubic-bezier(.5,0,.8,.4)'});
    }
    finales.push(vuela
      ? logo.animate({transform: ['none', `translate(${lugar.x - aqui.x}px,${lugar.y - aqui.y}px) scale(${lugar.width / aqui.width})`]}, {...irse, duration: 950, easing: 'cubic-bezier(.6,0,.2,1)'})
      : logo.animate({opacity: 0}, {...irse, duration: 350}));
    // el logo se quita de en medio y entonces nace el mapa
    await esperar(vuela ? 420 : 200);
    empezar();
    await Promise.allSettled(finales.map(a => a.finished));
  }
  cortina.remove();
};
