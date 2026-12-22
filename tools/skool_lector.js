// Lee la lista de miembros de Skool DESDE EL NAVEGADOR y baja `skool-miembros.json`.
//
// Para cuando Skool no deja leer desde nuestro servidor (`probar` dice «bloqueado»).
//   1. En Chrome, entra a Skool con la CUENTA SECUNDARIA y abre
//      https://www.skool.com/irremplazables/-/members
//   2. F12 → Console → pega este archivo completo → Enter. Tarda como medio minuto.
//   3. python tools/skool_fotos.py importar ~/Downloads/skool-miembros.json
//
// Solo pide las mismas páginas que verías tú, una por una y con pausa. No lee ni guarda la sesión, no
// manda nada a ningún lado: el archivo se queda en tu computadora. Trae nombres de personas: bórralo
// al terminar y no lo subas al repo (.gitignore ya lo ignora).
(async () => {
  const PAUSA_MS = 1500, MAXIMO = 60;
  const grupo = location.pathname.split('/')[1];
  if (location.hostname !== 'www.skool.com' || !/^\/[a-z0-9-]+\/-\/members/.test(location.pathname)) {
    return console.error('Abre primero la página de miembros de tu comunidad.');
  }
  const personas = new Map();
  let total = null, hay = null, paginas = 0, error = null;
  for (let n = 1; n <= MAXIMO; n++) {
    if (n > 1) await new Promise((r) => setTimeout(r, PAUSA_MS));
    let props;
    try {
      const r = await fetch(`/${grupo}/-/members?p=${n}`, { credentials: 'same-origin' });
      if (!r.ok || r.redirected) throw new Error(`Skool contestó ${r.status}`);
      const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
      props = JSON.parse(doc.getElementById('__NEXT_DATA__').textContent).props.pageProps;
      if (!Array.isArray(props.users)) throw new Error('la página no trae la lista');
    } catch (e) { error = e.message; break; }
    paginas = n;
    total = props.total ?? total;
    hay = props.totalPages ?? hay;
    const antes = personas.size;
    for (const u of props.users) {
      if (!u?.id || personas.has(u.id)) continue;
      personas.set(u.id, {
        uid: u.id,
        nombre: [u.firstName, u.lastName].filter(Boolean).join(' '),
        membresia: u.member?.id ?? null,
        foto: u.metadata?.pictureProfile || u.metadata?.pictureBubble || null,
        entro: u.member?.approvedAt || u.member?.createdAt || null,
        correo: u.email || null,
      });
    }
    console.log(`página ${n}${hay ? ` de ${hay}` : ''}: ${personas.size} personas${total ? ` de ${total}` : ''}`);
    if (personas.size === antes || (hay && n >= hay)) break;
  }
  if (error) console.warn(`Se detuvo: ${error}`);
  if (!personas.size) return console.error('No se leyó a nadie: no se baja ningún archivo.');
  if (total && personas.size < total) console.warn(`Faltan ${total - personas.size} personas. El archivo sirve con las que sí llegaron.`);
  const url = URL.createObjectURL(new Blob(
    [JSON.stringify({ version: 1, total, paginas, personas: [...personas.values()] })], { type: 'application/json' }));
  const a = Object.assign(document.createElement('a'), { href: url, download: 'skool-miembros.json' });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  console.log(`Listo: skool-miembros.json con ${personas.size} personas.`);
})();
