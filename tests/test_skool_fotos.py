"""Las fotos de Skool (docs/os-v4/SKOOL-FOTOS.md): leer la lista, saber quién es quién, copiar la foto y
enseñarla en el buscador. Todo con gente inventada, sin red y con S3 y DynamoDB falsos."""
from __future__ import annotations

import io
import json
import logging
from types import SimpleNamespace

import pytest
from PIL import Image

from pipeline import skool_fotos as sf
from pipeline import skool_lista as sl
from worker import skool_fotos as _worker  # noqa: F401 — su basicConfig corre antes que caplog

COOKIE = "cookie-de-mentira-0123456789"
BUCKET = "bucket-de-prueba"


def uid(n) -> str:
    return f"{n:032x}"


def usuario(n, nombre="Ana", apellido="López", entro="2026-10-05T12:00:00.123456789Z", **extra):
    u = {"id": uid(n), "name": f"ana-{n}", "email": "", "firstName": nombre, "lastName": apellido,
         "metadata": {"pictureProfile": f"https://assets.skool.com/f/{uid(n)}/foto{n}-md.jpg",
                      "spData": '{"lv":3}'},
         "member": {"id": uid(n + 5000), "approvedAt": entro, "role": "member"}}
    u.update(extra)
    return u


def html(usuarios, total=None, paginas=None) -> str:
    props = {"users": usuarios, "total": total, "totalPages": paginas}
    return ('<html><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps({"props": {"pageProps": props}}) + "</script></html>")


def jpeg(color="red", tam=(400, 300), formato="JPEG", modo="RGB", **kw) -> bytes:
    b = io.BytesIO()
    Image.new(modo, tam, color).save(b, formato, **kw)
    return b.getvalue()


class Resp:
    def __init__(self, cuerpo=b"", status=200, headers=None):
        self.content = cuerpo.encode() if isinstance(cuerpo, str) else cuerpo
        self.status_code, self.headers = status, headers or {}

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def close(self):
        pass


class Http:
    """`requests` de mentira: páginas de miembros en orden y una foto para todo lo demás."""

    def __init__(self, paginas=(), foto=None):
        self.paginas, self.foto = list(paginas), foto or Resp(jpeg())
        self.pedidos = []

    def get(self, url, **kw):
        self.pedidos.append((url, kw))
        if "/-/members" in url:
            r = self.paginas[int(url.rsplit("=", 1)[1]) - 1]
            r = r() if callable(r) else r
            return r if isinstance(r, Resp) else Resp(r)
        return self.foto(url) if callable(self.foto) else self.foto

    @property
    def fotos(self):
        return [u for u, _ in self.pedidos if "assets." in u]


def leer(http, **kw):
    return sl.leer(COOKIE, http=http, dormir=lambda s: None, **kw)


# --- la lista ---------------------------------------------------------------

def test_lee_todas_las_paginas_y_quita_repetidos():
    http = Http([html([usuario(1), usuario(2)], 3, 2), html([usuario(2), usuario(3)], 3, 2)])
    r = leer(http)
    assert [p.uid for p in r.personas] == [uid(1), uid(2), uid(3)]
    assert r.completa and r.error is None and r.paginas == 2
    p = r.personas[0]
    assert (p.nombre, p.membresia, p.correo) == ("Ana López", uid(5001), None)
    assert p.entro.isoformat() == "2026-10-05T12:00:00.123456+00:00"


def test_la_cookie_solo_va_a_skool_y_sin_redirecciones():
    http = Http([html([usuario(1)], 1, 1)])
    leer(http)
    (url, kw), = http.pedidos
    assert url == "https://www.skool.com/irremplazables/-/members?p=1"
    assert kw["allow_redirects"] is False and kw["headers"]["Cookie"] == f"auth_token={COOKIE}"
    assert kw["headers"]["User-Agent"].startswith("irremplazables-os/"), "no se disfraza de navegador"


def test_si_skool_repite_la_primera_pagina_se_detiene_e_incompleta():
    misma = html([usuario(1), usuario(2)], 400, 14)
    http = Http([misma] * 14)
    r = leer(http)
    assert len(http.pedidos) == 2 and len(r.personas) == 2 and not r.completa


@pytest.mark.parametrize("respuesta, codigo", [
    (Resp(status=302, headers={"location": "https://www.skool.com/login?redirect=x"}), sl.SESION_VENCIDA),
    (Resp(status=307, headers={"location": "/irremplazables/about"}), sl.SIN_ACCESO),
    (Resp(status=401), sl.SESION_VENCIDA), (Resp(status=404), sl.SIN_ACCESO),
    (Resp(status=403), sl.BLOQUEADO), (Resp(status=429), sl.BLOQUEADO), (Resp(status=202), sl.BLOQUEADO),
    (Resp(status=500), sl.FALLA), (Resp("<html>hola</html>"), sl.FORMATO),
    (Resp('<script id="__NEXT_DATA__">{roto</script>'), sl.FORMATO),
    (Resp('<script id="__NEXT_DATA__">{"props":{"pageProps":{}}}</script>'), sl.FORMATO),
])
def test_cada_no_tiene_su_codigo_y_no_se_reintenta(respuesta, codigo):
    http = Http([html([usuario(1)], 60, 2), respuesta])
    r = leer(http)
    assert r.error == codigo and len(r.personas) == 1 and len(http.pedidos) == 2


def test_la_red_caida_no_ensena_la_cookie():
    def truena():
        raise RuntimeError(f"no se pudo con {COOKIE}")
    r = leer(Http([truena]))
    assert r.error == sl.FALLA and COOKIE not in repr(r)


@pytest.mark.parametrize("cookie", ["", "  ", "a b", "a;b", "a\nHost: x"])
def test_una_cookie_rara_ni_se_manda(cookie):
    http = Http([html([usuario(1)], 1, 1)])
    assert sl.leer(cookie, http=http).error == sl.SESION_VENCIDA and http.pedidos == []


def test_basta_corta_antes():
    http = Http([html([usuario(1)], 90, 3), html([usuario(2)], 90, 3), html([usuario(3)], 90, 3)])
    leer(http, basta=lambda ps: any(p.uid == uid(1) for p in ps))
    assert len(http.pedidos) == 1


def test_usuarios_rotos_se_saltan():
    http = Http([html([None, 7, {"id": None}, {"id": uid(9)}, usuario(1, metadata=None, member="x")], 2, 1)])
    r = leer(http)
    assert [p.uid for p in r.personas] == [uid(9), uid(1)]
    assert r.personas[1].foto is None and r.personas[1].entro is None


def test_el_archivo_del_navegador():
    d = {"version": 1, "total": 2, "paginas": 1, "personas": [
        {"uid": uid(1), "nombre": "Ana López", "membresia": None, "foto": None,
         "entro": "2026-10-05T12:00:00Z", "correo": None}, {"uid": uid(1)}, {"nombre": "sin id"}, 4]}
    r = sl.de_archivo(d)
    assert [p.uid for p in r.personas] == [uid(1)] and r.total == 2 and not r.completa
    for malo in ([], {}, {"version": 2, "personas": []}, {"version": 1}):
        with pytest.raises(sl.LecturaError):
            sl.de_archivo(malo)


# --- quién es quién ---------------------------------------------------------

def fila(correo, nombre="Ana López", ingreso="2026-10-05 07:00:00+00", **extra):
    return {"pk": correo, "correo": correo, "nombre": nombre, "ingreso": ingreso, **extra}


def gente(*usuarios):
    return [sl.persona(u) for u in usuarios]


def como(enlace):
    return {f["pk"]: (p.uid, c) for f, p, c in enlace.pares}


def test_el_id_gana_a_todo():
    e = sf.enlazar([fila("a@x.co", nombre="Otro Nombre", ingreso=None, skool_uid=uid(2))],
                   gente(usuario(1), usuario(2, "Cambió", "De Nombre")))
    assert como(e) == {"a@x.co": (uid(2), "skool_uid")}


def test_el_id_de_stickyhive_sirve_si_es_el_de_skool_y_si_no_se_ignora():
    e = sf.enlazar([fila("a@x.co", nombre="", skool_id=uid(1)),
                    fila("b@x.co", nombre="", skool_id=uid(5002)),
                    fila("c@x.co", nombre="", skool_id="7f0c1f3a-0000-4000-8000-000000000001")],
                   gente(usuario(1), usuario(2), usuario(3)))
    assert como(e) == {"a@x.co": (uid(1), "skool_id"), "b@x.co": (uid(2), "skool_id")}


def test_un_homonimo_sin_fecha_o_con_otro_correo_deja_la_duda():
    e = sf.enlazar([fila("a@x.co")], gente(usuario(1), usuario(2, member={})))
    assert not e.pares and len(e.dudosos) == 1
    e = sf.enlazar([fila("a@x.co"), fila("b@x.co", ingreso=None)], gente(usuario(1)))
    assert not e.pares and len(e.dudosos) == 2
    e = sf.enlazar([fila("a@x.co")], gente(usuario(1, email="otra@x.co")))
    assert not e.pares and len(e.dudosos) == 1


def test_dos_filas_con_el_mismo_id_salen_como_dudosas():
    e = sf.enlazar([fila("a@x.co", skool_uid=uid(1)), fila("b@x.co", skool_uid=uid(1)),
                    fila("c@x.co")], gente(usuario(1)))
    assert not e.pares and {f["pk"] for f, _ in e.dudosos} == {"a@x.co", "b@x.co"}
    assert (e.sin_persona, e.sin_fila) == (1, 0)


def test_por_correo_si_skool_lo_manda():
    e = sf.enlazar([fila("a@x.co", nombre="Nada")], gente(usuario(1, email="A@x.co")))
    assert como(e) == {"a@x.co": (uid(1), "correo")}


def test_nombre_y_fecha_ignora_acentos():
    e = sf.enlazar([fila("a@x.co", nombre="ANA LOPEZ")], gente(usuario(1)))
    assert como(e) == {"a@x.co": (uid(1), "nombre_y_fecha")}


def test_el_nombre_solo_nunca_alcanza():
    for ingreso in ("2026-01-01 00:00:00+00", None):
        e = sf.enlazar([fila("a@x.co", ingreso=ingreso)], gente(usuario(1)))
        assert not e.pares and len(e.dudosos) == 1


def test_dos_iguales_el_mismo_dia_quedan_dudosos_por_los_dos_lados():
    e = sf.enlazar([fila("a@x.co")], gente(usuario(1), usuario(2)))
    assert not e.pares and len(e.dudosos) == 1
    e = sf.enlazar([fila("a@x.co"), fila("b@x.co")], gente(usuario(1)))
    assert not e.pares and len(e.dudosos) == 2


def test_dos_homonimos_de_dias_distintos_si_se_separan():
    e = sf.enlazar([fila("a@x.co"), fila("b@x.co", ingreso="2026-06-01 10:00:00+00")],
                   gente(usuario(1), usuario(2, entro="2026-06-01T15:00:00Z")))
    assert como(e) == {"a@x.co": (uid(1), "nombre_y_fecha"), "b@x.co": (uid(2), "nombre_y_fecha")}


def test_quien_ya_tiene_id_no_se_vuelve_a_adivinar():
    e = sf.enlazar([fila("a@x.co", skool_uid=uid(77))], gente(usuario(1)))
    assert not e.pares and not e.dudosos and (e.sin_persona, e.sin_fila) == (1, 1)


def test_las_cuentas_cuadran():
    e = sf.enlazar([fila("a@x.co"), fila("b@x.co", nombre="Nadie Más"),
                    fila("c@x.co", nombre="Eva Ríos", ingreso=None), fila("d@x.co", skool_uid=uid(88))],
                   gente(usuario(1), usuario(2, "Luis", "Paz"), usuario(3, "Eva", "Ríos")))
    assert (len(e.pares), len(e.dudosos), e.sin_persona, e.sin_fila) == (1, 1, 2, 2)


# --- la foto ----------------------------------------------------------------

@pytest.mark.parametrize("url", [
    None, "", "http://assets.skool.com/a.jpg", "https://assets.skool.com.malo.co/a.jpg",
    "https://malo.co/assets.skool.com/a.jpg", "https://assets.skool.com@malo.co/a.jpg",
    "https://x:y@assets.skool.com/a.jpg", "https://assets.skool.com:8443/a.jpg",
    "http://169.254.169.254/latest", "file:///etc/passwd", "https://[roto"])
def test_solo_se_baja_del_host_de_fotos_de_skool(url):
    http = Http()
    assert not sf.liga_valida(url)
    with pytest.raises(sf.FotoError):
        sf.bajar(url, http)
    assert http.pedidos == []


def test_bajar_no_manda_la_sesion_ni_sigue_redirecciones_y_tiene_tope(monkeypatch):
    http = Http()
    sf.bajar("https://assets.skool.com/f/a/b.jpg", http)
    kw = http.pedidos[0][1]
    assert "Cookie" not in kw["headers"] and kw["allow_redirects"] is False and kw["stream"] is True
    with pytest.raises(sf.FotoError, match="http_302"):
        sf.bajar("https://assets.skool.com/a.jpg", Http(foto=Resp(status=302)))
    monkeypatch.setattr(sf, "FOTO_MAXIMO", 10)
    with pytest.raises(sf.FotoError, match="grande"):
        sf.bajar("https://assets.skool.com/a.jpg", http)


def test_achicar_deja_un_jpeg_cuadrado_sin_metadatos():
    exif = Image.Exif()
    exif[0x010F] = "MARCA-DEL-CELULAR"
    exif[0x0112] = 6
    datos = sf.achicar(jpeg(tam=(800, 500), exif=exif, comment=b"comentario"))
    im = Image.open(io.BytesIO(datos))
    assert (im.format, im.size, im.mode) == ("JPEG", (192, 192), "RGB")
    assert not im.getexif() and b"MARCA" not in datos and b"comentario" not in datos


@pytest.mark.parametrize("formato, modo", [("PNG", "RGBA"), ("PNG", "P"), ("PNG", "L"), ("GIF", "P"),
                                           ("WEBP", "RGB"), ("JPEG", "CMYK")])
def test_achicar_acepta_los_formatos_de_siempre(formato, modo):
    color = 0 if modo in ("P", "L") else None
    assert Image.open(io.BytesIO(sf.achicar(jpeg(color, (50, 90), formato, modo)))).size == (192, 192)


def test_una_transparencia_queda_blanca():
    im = Image.open(io.BytesIO(sf.achicar(jpeg((0, 0, 0, 0), (50, 50), "PNG", "RGBA"))))
    assert min(im.getpixel((90, 90))) > 250


def test_lo_que_no_es_imagen_no_pasa(monkeypatch):
    for malo in (b"", b"<svg/>", b"%PDF-1.4", jpeg()[:200]):
        with pytest.raises(sf.FotoError):
            sf.achicar(malo)
    monkeypatch.setattr(sf, "PIXELES_MAXIMO", 100)
    with pytest.raises(sf.FotoError, match="grande"):
        sf.achicar(jpeg())


# --- con S3 y DynamoDB falsos -----------------------------------------------

@pytest.fixture
def mundo(os_dynamo, monkeypatch):
    import boto3
    monkeypatch.setenv("MEDIA_BUCKET", BUCKET)
    monkeypatch.setenv("SSM_SKOOL_SESION", "/prueba/skool/auth_token")
    monkeypatch.setattr(sf, "PAUSA_FOTO_S", 0)
    monkeypatch.setattr(sl, "PAUSA_S", 0)
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=BUCKET)
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    sf.olvidar_cache()
    t = os_dynamo.tabla("miembros")

    def alta(correo, **extra):
        t.put_item(Item={k: v for k, v in fila(correo, **extra).items() if v is not None}
                   | {"sk": "MIEMBRO", "estado": "ok"})

    def leer_fila(correo):
        return t.get_item(Key={"pk": correo, "sk": "MIEMBRO"})["Item"]

    def keys():
        return [o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]

    def red(http):
        import requests
        monkeypatch.setattr(requests, "get", http.get)
        return http
    yield SimpleNamespace(alta=alta, fila=leer_fila, keys=keys, red=red, s3=s3, dynamo=os_dynamo)
    sf.olvidar_cache()


def sesion(valor=COOKIE):
    import boto3
    boto3.client("ssm").put_parameter(Name="/prueba/skool/auth_token", Value=valor,
                                      Type="SecureString", Overwrite=True)


def test_sincronizar_copia_liga_y_no_repite(mundo):
    from worker import skool_fotos as w
    sesion()
    mundo.alta("a@x.co")
    mundo.alta("b@x.co", nombre="Luis Paz")
    mundo.alta("c@x.co", nombre="Sin Foto")
    http = mundo.red(Http([html([usuario(1), usuario(2, "Luis", "Paz"),
                                 usuario(3, "Sin", "Foto", metadata={})], 3, 1)]))
    r = w.handler({"accion": "sincronizar"})
    assert (r["nuevas"], r["sin_foto"], r["ligadas"], r["completa"]) == (2, 1, 3, True)
    a = mundo.fila("a@x.co")
    assert a["skool_uid"] == uid(1) and sf._KEY_OK.match(a["foto_key"])
    assert sorted(mundo.keys()) == sorted([a["foto_key"], mundo.fila("b@x.co")["foto_key"]])
    assert not any("a@x" in k or uid(1) in k for k in mundo.keys())
    assert "foto_key" not in mundo.fila("c@x.co") and mundo.fila("c@x.co")["skool_uid"] == uid(3)

    antes = len(http.fotos)
    r = w.handler({"accion": "sincronizar"})
    assert r["iguales"] == 2 and "nuevas" not in r and len(http.fotos) == antes

    # cambió su foto en Skool: misma key, contenido nuevo
    http.paginas = [html([usuario(1, metadata={"pictureProfile": "https://assets.skool.com/f/z/otra.jpg"})], 1, 1)]
    http.foto = Resp(jpeg("blue"))
    assert w.handler({"accion": "sincronizar"})["nuevas"] == 1
    assert mundo.fila("a@x.co")["foto_key"] == a["foto_key"] and len(mundo.keys()) == 2


def test_una_foto_que_falla_no_detiene_a_las_demas_pero_cinco_seguidas_si(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    for n in range(1, 10):
        mundo.alta(f"m{n}@x.co", nombre=f"Persona {'abcdefghij'[n]}")
    personas = gente(*[usuario(n, "Persona", "abcdefghij"[n]) for n in range(1, 10)])
    http = Http(foto=lambda url: Resp(status=404) if "foto1-" in url else Resp(jpeg()))
    hecho = sf.aplicar(sf.enlazar(dyn.filas(), personas), s3=mundo.s3, bucket=BUCKET, http=http)
    assert hecho["con_error"] == 1 and hecho["nuevas"] == 8
    for n in range(1, 10):
        mundo.alta(f"m{n}@x.co", nombre=f"Persona {'abcdefghij'[n]}")
    http = Http(foto=Resp(status=403))
    hecho = sf.aplicar(sf.enlazar(dyn.filas(), personas), s3=mundo.s3, bucket=BUCKET, http=http)
    assert hecho["detenida"] == 1 and len(http.fotos) == 5


def test_se_corta_antes_de_quedarse_sin_tiempo_y_retoma(mundo):
    from worker import skool_fotos as w
    sesion()
    mundo.alta("a@x.co")
    mundo.alta("b@x.co", nombre="Luis Paz")
    mundo.red(Http([html([usuario(1), usuario(2, "Luis", "Paz")], 2, 1)]))
    quedan = iter([200_000, 1_000])
    r = w.handler({"accion": "sincronizar"},
                  SimpleNamespace(get_remaining_time_in_millis=lambda: next(quedan)))
    assert (r["nuevas"], r["pendientes"]) == (1, 1)
    r = w.handler({"accion": "sincronizar"})
    assert (r["nuevas"], r["iguales"]) == (1, 1)


def test_si_en_el_camino_la_fila_ya_es_de_otro_id_no_se_le_pone_la_foto(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    mundo.alta("a@x.co")
    enlace = sf.enlazar(dyn.filas(), gente(usuario(1)))
    dyn.ligar("a@x.co", uid(9))
    hecho = sf.aplicar(enlace, s3=mundo.s3, bucket=BUCKET, http=Http())
    assert hecho["sin_ligar"] == 1 and mundo.keys() == [] and "foto_key" not in mundo.fila("a@x.co")


def test_fotos_rotas_repartidas_no_atoran_la_segunda_corrida(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    nombres = [f"Persona {a}{b}" for a in "abcd" for b in "abcdefgh"]
    for n, nombre in enumerate(nombres):
        mundo.alta(f"m{n}@x.co", nombre=nombre)
    personas = gente(*[usuario(n, *nombre.split()) for n, nombre in enumerate(nombres)])
    rotas = {f"foto{n}-" for n in range(0, 32, 5)}

    def corrida():
        http = Http(foto=lambda u: Resp(status=404) if any(r in u for r in rotas) else Resp(jpeg()))
        # en orden, para que las rotas queden repartidas
        e = sf.enlazar(sorted(dyn.filas(), key=lambda f: int(f["pk"][1:-5])), personas)
        e.pares.sort(key=lambda x: int(x[0]["pk"][1:-5]))
        return sf.aplicar(e, s3=mundo.s3, bucket=BUCKET, http=http)
    corrida()
    segunda = corrida()
    assert "detenida" not in segunda and (segunda["iguales"], segunda["con_error"]) == (25, 7)


def test_si_quita_su_foto_en_skool_deja_de_salir_y_puede_volver(mundo, monkeypatch):
    from worker import skool_fotos as w
    monkeypatch.setenv("FOTOS_BUSCADOR", "1")
    sesion()
    mundo.alta("a@x.co")
    http = mundo.red(Http([html([usuario(1)], 1, 1)]))
    w.handler({"accion": "sincronizar"})
    key = mundo.fila("a@x.co")["foto_key"]
    assert sf.para_buscador([mundo.fila("a@x.co")])[0]
    http.paginas = [html([usuario(1, metadata={})], 1, 1)]
    assert w.handler({"accion": "sincronizar"})["retiradas"] == 1
    assert sf.para_buscador([mundo.fila("a@x.co")]) == [None]
    http.paginas = [html([usuario(1)], 1, 1)]
    w.handler({"accion": "sincronizar"})
    assert sf.para_buscador([mundo.fila("a@x.co")])[0] and mundo.fila("a@x.co")["foto_key"] == key
    # una liga de otro sitio no es «quitó su foto»: si Skool cambia de host no desaparecen todas
    http.paginas = [html([usuario(1, metadata={"pictureProfile": "https://nuevo.skool.com/a.jpg"})], 1, 1)]
    w.handler({"accion": "sincronizar"})
    assert sf.para_buscador([mundo.fila("a@x.co")])[0]


def test_unir_a_media_corrida_no_regresa_la_cara_equivocada(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    mundo.alta("a@x.co", skool_uid=uid(2))
    enlace = sf.enlazar(dyn.filas(), gente(usuario(2)))
    dyn.ligar("a@x.co", uid(1), a_mano=True)
    sf.aplicar(enlace, s3=mundo.s3, bucket=BUCKET, http=Http())
    assert mundo.keys() == [] and "foto_fuente" not in mundo.fila("a@x.co")


def test_probar_no_guarda_fotos(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    from worker import skool_fotos as w
    sesion()
    mundo.alta("a@x.co")
    mundo.red(Http([html([usuario(1)], 1, 1)]))
    r = w.handler({"accion": "probar"})
    assert r["foto"] == "ok" and r["con_foto"] == 1 and mundo.keys() == []
    assert "skool_uid" not in mundo.fila("a@x.co") and "pausa" not in dyn.estado()


# --- alguien entró ----------------------------------------------------------

def mensaje(correo, intento=1):
    return {"Records": [{"body": json.dumps({"tipo": "foto_alta", "correo": correo, "intento": intento})}]}


def test_el_alta_trae_su_foto_y_solo_la_suya(mundo):
    from worker import skool_fotos as w
    sesion()
    mundo.alta("a@x.co", ingreso=None, skool_entro="2026-10-05 12:03:00+00")
    mundo.alta("b@x.co", nombre="Luis Paz")
    http = mundo.red(Http([html([usuario(1), usuario(2, "Luis", "Paz")], 60, 2)]))
    w.handler(mensaje("a@x.co"))
    assert mundo.fila("a@x.co")["foto_key"] and "foto_key" not in mundo.fila("b@x.co")
    assert len(http.fotos) == 1 and len(http.pedidos) == 2, "ya la encontró: no pide otra página"


def test_si_todavia_no_sale_se_reintenta_tres_veces(mundo, monkeypatch):
    from pipeline import jobs
    from worker import skool_fotos as w
    sesion()
    mundo.alta("nueva@x.co", nombre="Recién Llegada")
    mundo.red(Http([html([usuario(1)], 1, 1)]))
    vistos = []
    monkeypatch.setattr(jobs, "encolar_foto_alta", lambda *a: vistos.append(a))
    for n in (1, 2, 3):
        w.handler(mensaje("nueva@x.co", n))
    assert vistos == [("nueva@x.co", 2, 900), ("nueva@x.co", 3, 900)]


def test_una_homonima_de_ayer_no_le_presta_su_cara_a_quien_entra_hoy(mundo, monkeypatch):
    """La de ayer ya sale en Skool y aún no tiene fila; la de hoy tiene fila y aún no sale en Skool."""
    from pipeline import jobs
    from worker import skool_fotos as w
    sesion()
    vistos = []
    monkeypatch.setattr(jobs, "encolar_foto_alta", lambda *a: vistos.append(a))
    mundo.alta("hoy@x.co", ingreso=None, skool_entro="2026-12-21 10:00:00+00")
    ayer = usuario(1, entro="2026-12-20T20:00:00Z")
    http = mundo.red(Http([html([ayer], 1, 1)]))
    w.handler(mensaje("hoy@x.co"))
    assert "skool_uid" not in mundo.fila("hoy@x.co") and vistos == [("hoy@x.co", 2, 900)]
    http.paginas = [html([usuario(2, entro="2026-12-21T09:50:00Z"), ayer], 2, 1)]
    w.handler(mensaje("hoy@x.co", 2))
    assert mundo.fila("hoy@x.co")["skool_uid"] == uid(2)


def test_un_alta_no_le_quita_su_persona_a_una_homonima(mundo, monkeypatch):
    """Entran con 30 minutos de diferencia y la nueva aún no sale. La primera ya está ligada, o tiene
    solo la hora del CSV (corrida por la zona horaria): en los dos casos la persona es suya."""
    from pipeline import jobs
    from worker import skool_fotos as w
    monkeypatch.setattr(jobs, "encolar_foto_alta", lambda *a: None)
    sesion()
    mundo.red(Http([html([usuario(1, entro="2026-12-21T11:00:00Z")], 1, 1)]))
    mundo.alta("nueva@x.co", ingreso=None, skool_entro="2026-12-21 11:35:00+00")
    for primera in ({"skool_uid": uid(1)}, {}):
        mundo.alta("primera@x.co", ingreso="2026-12-21 05:00:00+00", **primera)
        w.handler(mensaje("nueva@x.co"))
        assert "skool_uid" not in mundo.fila("nueva@x.co")


def test_los_margenes_de_nombre_y_fecha():
    def liga(horas, **kw):
        entro = f"2026-10-{5 + horas // 24:02d}T{horas % 24:02d}:00:00Z"
        return bool(sf.enlazar([fila("a@x.co", ingreso="2026-10-05 00:00:00+00")],
                               gente(usuario(1, entro=entro)), **kw).pares)
    assert liga(26) and not liga(27)
    assert liga(2, margen=sf.MARGEN_ALTA) and not liga(3, margen=sf.MARGEN_ALTA)


def test_unir_mientras_sube_no_deja_visible_la_cara_anterior(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    mundo.alta("a@x.co", skool_uid=uid(2))
    enlace = sf.enlazar(dyn.filas(), gente(usuario(2)))

    class S3Lento:
        def put_object(self, **kw):       # en medio lo unen a otra persona y otra corrida le pone su foto
            dyn.ligar("a@x.co", uid(1), a_mano=True)
            dyn.guardar_foto("a@x.co", uid(1), "la-buena")
            return mundo.s3.put_object(**kw)
    sf.aplicar(enlace, s3=S3Lento(), bucket=BUCKET, http=Http())
    assert "foto_fuente" not in mundo.fila("a@x.co")


def test_dos_filas_con_el_mismo_id_dejan_de_ensenar_foto(mundo):
    from worker import skool_fotos as w
    sesion()
    for correo in ("a@x.co", "b@x.co"):
        mundo.alta(correo, skool_uid=uid(1), foto_key=sf.key_nueva(), foto_fuente="x")
    mundo.red(Http([html([usuario(1)], 1, 1)]))
    assert w.handler({"accion": "sincronizar"})["dudosas"] == 2
    assert "foto_fuente" not in mundo.fila("a@x.co") and "foto_fuente" not in mundo.fila("b@x.co")


def test_una_lista_vacia_no_es_que_salio_bien(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    from worker import skool_fotos as w
    sesion()
    dyn.guardar_estado("alta", {}, pausa=sl.BLOQUEADO)
    mundo.red(Http([html([], 0, 1)]))
    assert w.handler({"accion": "probar"})["error"] == sl.SIN_ACCESO
    assert dyn.estado()["pausa"] == sl.SIN_ACCESO


@pytest.mark.parametrize("accion", ["probar", "sincronizar"])
def test_una_falla_de_red_no_quita_la_pausa(mundo, accion):
    from pipeline.dynamo import skool_fotos as dyn
    from worker import skool_fotos as w
    sesion()
    dyn.guardar_estado("alta", {}, pausa=sl.BLOQUEADO)
    mundo.red(Http([Resp(status=500)]))
    assert w.handler({"accion": accion})["error"] == sl.FALLA
    assert dyn.estado()["pausa"] == sl.BLOQUEADO


def test_si_skool_dice_que_no_las_altas_se_detienen_hasta_que_probar_salga_bien(mundo):
    from pipeline.dynamo import skool_fotos as dyn
    from worker import skool_fotos as w
    sesion()
    mundo.alta("a@x.co", ingreso=None, skool_entro="2026-10-05 12:11:00+00")
    http = mundo.red(Http([Resp(status=403)]))
    w.handler(mensaje("a@x.co"))
    w.handler(mensaje("a@x.co"))
    assert len(http.pedidos) == 1 and dyn.estado()["pausa"] == sl.BLOQUEADO
    http.paginas = [html([usuario(1)], 1, 1)]
    w.handler({"accion": "probar"})
    w.handler(mensaje("a@x.co"))
    assert "pausa" not in dyn.estado() and mundo.fila("a@x.co")["foto_key"]


def test_sin_sesion_no_se_toca_skool(mundo):
    from worker import skool_fotos as w
    http = mundo.red(Http())
    assert w.handler({"accion": "probar"})["error"] == sl.SESION_VENCIDA and http.pedidos == []


def test_mensajes_raros_se_descartan(mundo):
    from worker import skool_fotos as w
    http = mundo.red(Http())
    for cuerpo in ({}, {"tipo": "otro", "correo": "a@x.co"}, {"tipo": "foto_alta", "correo": 7}):
        w.handler({"Records": [{"body": json.dumps(cuerpo)}]})
    w.handler(mensaje("nadie@x.co"))
    assert http.pedidos == []


def test_los_logs_no_dicen_quien(mundo, caplog):
    from worker import skool_fotos as w
    sesion()
    mundo.alta("secreta@x.co", ingreso="2026-10-05 12:11:00+00")
    mundo.red(Http([html([usuario(1)], 1, 1)], foto=Resp(status=500)))
    with caplog.at_level(logging.DEBUG):
        w.handler(mensaje("secreta@x.co"))
        w.handler({"accion": "sincronizar"})
    propios = " ".join(r.getMessage() for r in caplog.records if "skool_fotos" in r.name)
    assert propios
    for dato in ("secreta", "Ana", uid(1), COOKIE, "assets.skool"):
        assert dato not in propios


# --- el webhook -------------------------------------------------------------

SECRETO = "secreto-de-prueba-0123456789abcdef"


@pytest.fixture
def webhook(mundo, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from pipeline import jobs
    from server import skool_eventos_api as api
    monkeypatch.setenv("SKOOL_EVENTOS_SECRETO", SECRETO)
    monkeypatch.setenv("SKOOL_FOTOS_COLA_URL", "https://cola")
    app = FastAPI()
    app.include_router(api.router)
    cliente = TestClient(app)
    mundo.encolados = []
    monkeypatch.setattr(jobs, "encolar_foto_alta", lambda *a: mundo.encolados.append(a))

    def mandar(evento, correo="nueva@x.co", cuando="2026-12-22T10:00:00Z"):
        return cliente.post("/api/skool/eventos", json={
            "secreto": SECRETO, "evento": evento, "correo": correo, "nombre": "Nueva Persona",
            "cuando": cuando, "skool_id": "abc"})
    mundo.mandar = mandar
    return mundo


def test_un_alta_pide_la_foto_una_sola_vez(webhook):
    assert webhook.mandar("member_joined").status_code == 200
    assert webhook.mandar("member_joined").status_code == 200
    assert webhook.encolados == [("nueva@x.co",)]


def test_una_baja_no_pide_foto(webhook):
    webhook.alta("a@x.co")
    webhook.mandar("member_churned", "a@x.co")
    assert webhook.encolados == []


def test_si_la_cola_falla_el_alta_queda_igual(webhook, monkeypatch, caplog):
    from pipeline import jobs

    def truena(*a):
        raise RuntimeError("nueva@x.co")
    monkeypatch.setattr(jobs, "encolar_foto_alta", truena)
    assert webhook.mandar("member_joined").status_code == 200
    assert webhook.fila("nueva@x.co") and "nueva@x.co" not in caplog.text


def test_sin_cola_no_se_encola(webhook, monkeypatch):
    monkeypatch.delenv("SKOOL_FOTOS_COLA_URL")
    assert webhook.mandar("member_joined").status_code == 200 and webhook.encolados == []


# --- el buscador ------------------------------------------------------------

def test_la_foto_va_dentro_de_la_respuesta(mundo, monkeypatch):
    from pipeline.dynamo import entrar as dyn_entrar
    for campo in ("foto_key", "foto_fuente", "foto_oculta"):
        assert campo in dyn_entrar.CAMPOS
    key = sf.key_nueva()
    mundo.s3.put_object(Bucket=BUCKET, Key=key, Body=jpeg())
    con, sin = {"foto_key": key, "foto_fuente": "f1"}, {}
    assert sf.para_buscador([con]) == [None], "apagado mientras no diga FOTOS_BUSCADOR=1"
    monkeypatch.setenv("FOTOS_BUSCADOR", "1")
    a, b, c = sf.para_buscador([con, sin, {**con, "foto_oculta": True}])
    assert a.startswith("data:image/jpeg;base64,") and b is None and c is None
    assert sf.para_buscador([]) == []


def test_una_foto_que_no_se_lee_no_tira_la_busqueda(mundo, monkeypatch):
    monkeypatch.setenv("FOTOS_BUSCADOR", "1")
    otra = {"foto_key": "usuarios/privado/video.mp4"}
    mundo.s3.put_object(Bucket=BUCKET, Key=otra["foto_key"], Body=b"x")
    assert sf.para_buscador([{"foto_key": sf.key_nueva()}, otra, {"foto_key": 7}]) == [None] * 3


def test_la_cache_no_ensena_la_foto_vieja_y_no_crece_sin_fin(mundo, monkeypatch):
    monkeypatch.setenv("FOTOS_BUSCADOR", "1")
    monkeypatch.setattr(sf, "_CACHE_MAXIMO", 2)
    key = sf.key_nueva()
    mundo.s3.put_object(Bucket=BUCKET, Key=key, Body=jpeg("red"))
    uno, = sf.para_buscador([{"foto_key": key, "foto_fuente": "1"}])
    mundo.s3.put_object(Bucket=BUCKET, Key=key, Body=jpeg("blue"))
    assert sf.para_buscador([{"foto_key": key, "foto_fuente": "1"}]) == [uno]
    assert sf.para_buscador([{"foto_key": key, "foto_fuente": "2"}]) != [uno]
    sf.para_buscador([{"foto_key": key, "foto_fuente": "3"}])
    assert len(sf._cache) == 2


# --- la herramienta del dueño -----------------------------------------------

@pytest.fixture
def cli(mundo, monkeypatch):
    import importlib.util
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[1] / "tools" / "skool_fotos.py"
    spec = importlib.util.spec_from_file_location("cli_skool_fotos", ruta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "entorno_de", lambda n: SimpleNamespace(
        tablas_os="prueba-os", ssm_skool="/prueba/skool", es_prod=n == "prod"))
    monkeypatch.setattr(m, "bucket_de", lambda n: BUCKET)
    return m


def archivo(tmp_path, *usuarios):
    ps = [{"uid": p.uid, "nombre": p.nombre, "membresia": p.membresia, "foto": p.foto,
           "entro": p.entro.isoformat() if p.entro else None, "correo": None} for p in gente(*usuarios)]
    ruta = tmp_path / "skool-miembros.json"
    ruta.write_text(json.dumps({"version": 1, "total": len(ps), "paginas": 1, "personas": ps}))
    return str(ruta)


def test_importar_ensaya_y_luego_escribe(cli, mundo, tmp_path, capsys):
    from pipeline.dynamo import skool_fotos as dyn
    mundo.alta("a@x.co")
    mundo.red(Http())
    dyn.guardar_estado("alta", {}, pausa=sl.BLOQUEADO)
    ruta = archivo(tmp_path, usuario(1))
    assert cli.main(["importar", ruta]) == 0
    assert "ensayo" in capsys.readouterr().out and mundo.keys() == []
    assert cli.main(["importar", ruta, "--confirmar"]) == 0
    assert len(mundo.keys()) == 1 and dyn.estado()["pausa"] == sl.BLOQUEADO
    salida = capsys.readouterr().out
    assert "a@x.co" not in salida and "Ana" not in salida


def test_unir_a_quien_quedo_dudoso(cli, mundo, tmp_path, capsys):
    mundo.alta("a@x.co", ingreso=None)
    mundo.alta("b@x.co", nombre="Luis Paz", skool_uid=uid(2))
    mundo.red(Http())
    ruta = archivo(tmp_path, usuario(1))
    cli.main(["importar", ruta, "--ver-dudosas"])
    assert uid(1) in capsys.readouterr().out
    assert cli.main(["unir", "A@x.co", uid(2)]) == 1, "ese id ya es de otro"
    assert cli.main(["unir", "A@x.co", "-" + uid(2).upper()]) == 1, "aunque venga escrito distinto"
    assert cli.main(["unir", "nadie@x.co", uid(1)]) == 1
    assert cli.main(["unir", "A@x.co", uid(1)]) == 0
    cli.main(["importar", ruta, "--confirmar"])
    assert mundo.fila("a@x.co")["foto_key"]


def test_quitar_borra_todas_las_versiones_y_no_vuelve(cli, mundo, tmp_path):
    mundo.alta("a@x.co")
    mundo.red(Http())
    ruta = archivo(tmp_path, usuario(1))
    cli.main(["importar", ruta, "--confirmar"])
    key = mundo.fila("a@x.co")["foto_key"]
    mundo.s3.put_object(Bucket=BUCKET, Key=key, Body=b"otra version")
    mundo.s3.put_object(Bucket=BUCKET, Key=key + "x", Body=b"ajena")
    assert cli.main(["quitar", "a@x.co"]) == 0
    versiones = mundo.s3.list_object_versions(Bucket=BUCKET)
    assert [v["Key"] for v in versiones["Versions"]] == [key + "x"] and "DeleteMarkers" not in versiones
    cli.main(["importar", ruta, "--confirmar"])
    assert "foto_fuente" not in mundo.fila("a@x.co") and mundo.keys() == [key + "x"]
    assert cli.main(["mostrar", "a@x.co"]) == 0
    cli.main(["importar", ruta, "--confirmar"])
    assert mundo.fila("a@x.co")["foto_key"]


def versiones(mundo):
    return mundo.s3.list_object_versions(Bucket=BUCKET).get("Versions", [])


@pytest.mark.parametrize("orden", [["quitar", "a@x.co"], ["unir", "a@x.co", uid(9)], ["soltar", "a@x.co"]])
def test_si_falla_el_borrado_repetir_la_orden_lo_termina(cli, mundo, tmp_path, monkeypatch, orden):
    mundo.alta("a@x.co")
    mundo.red(Http())
    cli.main(["importar", archivo(tmp_path, usuario(1)), "--confirmar"])
    bueno = cli.borrar_del_bucket

    def truena(*a):
        raise RuntimeError("AccessDenied")
    monkeypatch.setattr(cli, "borrar_del_bucket", truena)
    with pytest.raises(RuntimeError):
        cli.main(orden)
    assert versiones(mundo) and "foto_fuente" not in mundo.fila("a@x.co"), "ya no se enseña"
    monkeypatch.setattr(cli, "borrar_del_bucket", bueno)
    assert cli.main(orden) == 0 and versiones(mundo) == []


def test_quitar_en_medio_de_una_corrida_no_deja_archivos_sin_duenio(cli, mundo):
    from pipeline.dynamo import skool_fotos as dyn
    mundo.alta("a@x.co")
    enlace = sf.enlazar(dyn.filas(), gente(usuario(1)))

    class S3Lento:
        def put_object(self, **kw):              # el dueño corre `quitar` justo mientras sube
            assert cli.main(["quitar", "a@x.co"]) == 0
            return mundo.s3.put_object(**kw)
    hecho = sf.aplicar(enlace, s3=S3Lento(), bucket=BUCKET, http=Http())
    assert hecho["ocultas"] == 1 and "nuevas" not in hecho
    assert cli.main(["quitar", "a@x.co"]) == 0 and versiones(mundo) == []


def test_la_tabla_es_la_del_entorno_pedido_aunque_la_terminal_diga_otra(cli, mundo, monkeypatch):
    mundo.alta("a@x.co")
    monkeypatch.setenv("OS_TABLAS", "otro-entorno")
    assert cli.main(["quitar", "a@x.co"]) == 0
    monkeypatch.setenv("OS_TABLAS", "prueba-os")
    assert mundo.fila("a@x.co")["foto_oculta"] is True


def test_quitar_sirve_con_el_servicio_apagado(cli, mundo, monkeypatch):
    """Con `skool_fotos=False` ya no hay Lambda; el bucket sale del stack de media."""
    import inspect
    fuente = inspect.getsource(cli)
    cuerpo = fuente[fuente.index("def bucket_de("):fuente.index("def invocar(")]
    assert "funcion(" not in cuerpo and "STACKS_MEDIA" in cuerpo
    mundo.alta("a@x.co", foto_key=sf.key_nueva(), foto_fuente="x")

    def sin_servicio(*_):
        raise SystemExit("no hay servicio")
    monkeypatch.setattr(cli, "funcion", sin_servicio)
    assert cli.main(["quitar", "a@x.co"]) == 0 and "foto_fuente" not in mundo.fila("a@x.co")


def test_deshacer_un_cruce(cli, mundo, tmp_path):
    mundo.alta("a@x.co", nombre="Ana Uno", skool_uid=uid(2))
    mundo.alta("b@x.co", nombre="Ana Dos", skool_uid=uid(1))
    assert cli.main(["unir", "a@x.co", uid(1)]) == 1
    assert cli.main(["soltar", "b@x.co"]) == 0
    assert cli.main(["unir", "a@x.co", uid(1)]) == 0
    assert cli.main(["unir", "b@x.co", uid(2)]) == 0
    assert (mundo.fila("a@x.co")["skool_uid"], mundo.fila("b@x.co")["skool_uid"]) == (uid(1), uid(2))


def test_no_truena_en_git_bash_de_windows():
    import os
    import subprocess
    import sys
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "tools/skool_fotos.py", "sesion"], cwd=raiz, input=b"\n",
                       capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert b"UnicodeEncodeError" not in r.stderr and "→".encode() in r.stdout


def test_la_sesion_se_sube_cifrada_y_no_se_imprime(cli, mundo, monkeypatch, capsys):
    import boto3
    monkeypatch.setattr(cli.getpass, "getpass", lambda *_: COOKIE + "\n")
    assert cli.main(["sesion"]) == 0
    p = boto3.client("ssm").get_parameter(Name="/prueba/skool/auth_token", WithDecryption=True)["Parameter"]
    assert (p["Type"], p["Value"]) == ("SecureString", COOKIE)
    assert COOKIE not in capsys.readouterr().out
    monkeypatch.setattr(cli.getpass, "getpass", lambda *_: "corta")
    assert cli.main(["sesion"]) == 1


def test_prod_pide_teclear_prod(cli, mundo, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "sí")
    mundo.alta("a@x.co", foto_key="miembros/x.jpg")
    assert cli.main(["quitar", "a@x.co", "--entorno", "prod"]) == 1
    assert mundo.fila("a@x.co")["foto_key"]
