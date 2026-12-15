"""Guía de clases · S1 — el admin «Clases», SIN GASTO.

El dueño crea las clases, sube el video de cada una DIRECTO a S3, lo confirma, mide su duración, lo ve
y archiva o restaura clases. Nada de lo de aquí llama a un proveedor de pago (ni AssemblyAI, ni Gemini,
ni OpenAI): procesar, el costo, el trabajo, el texto, publicar y las palabras clave llegan en S4.

    GET    /api/admin/clases?archivadas=0|1   las clases + los límites (la web no copia ninguno)
    POST   /api/admin/clases                  crear (idempotente por `clave`; número único entre vivas)
    PATCH  /api/admin/clases/{id}             editar número, título, resumen, fecha o liga
    POST   /api/admin/clases/{id}/subida      URL de subida (PUT a S3) + `token` de la subida; borrador → subiendo
    POST   /api/admin/clases/{id}/confirmar   HEAD a S3; subiendo → subido        (cuerpo opcional: `token`)
    POST   /api/admin/clases/{id}/medir       ffprobe sobre una URL firmada (8 s) → duración
    POST   /api/admin/clases/{id}/cancelar    subiendo → borrador                 (cuerpo opcional: `token`)
    GET    /api/admin/clases/{id}/video       vista previa del dueño: URL firmada de 2 h
    DELETE /api/admin/clases/{id}             ARCHIVA (borrado suave); no toca S3
    POST   /api/admin/clases/{id}/restaurar   deshace el archivado

Grabaciones (contrato v1 de docs/AULA-GRABACIONES.md; solo con OS_BACKEND=dynamo). Una clase con `curso`
es una lección del Aula; su `numero` es el lugar dentro del curso:

    GET    /api/admin/clases/{id}             la clase + su historial
    POST   /api/admin/clases/{id}/procesar    {"confirmar": false} → el costo; {"confirmar": true,
                                              "costo_visto_usd"} → subido|error → procesando (lo
                                              avanza el worker de Grabaciones)
    POST   /api/admin/clases/{id}/aprobar     {"texto"} publica el post · {"omitir": true} sin post
    POST   /api/admin/clases/{id}/sustituir   una clase nueva en borrador que ocupará el lugar de esta
    POST   /api/admin/clases/{id}/retirar     {"titulo"} confirmación fuerte: deja de servirse YA

Reglas que no se negocian:

  - **Solo el grupo `admin`, por el ROUTER.** `_exigir_admin` es una dependencia del router: una ruta
    nueva no puede olvidarla. `tests/test_clases_admin.py` recorre `app.routes` y exige 403 a un
    no-admin y 401 sin token en TODO lo que cuelgue de `/api/admin/clases`.
  - **Nada que venga del navegador es una clave de S3, un precio ni una duración.** El id y la clave
    (`clases/<id>/video.<ext>`) los fabrica el servidor; la extensión y el tipo salen de una lista
    cerrada; la duración la mide ffprobe. Los cuerpos llevan `extra="forbid"`: una `key` de más es 422.
  - **Los videos de `clases/` no los sirve el CDN, nunca.** La subida y la vista previa van con URLs
    firmadas de S3 (`media_sync.url_subida` / `url_firmada`, no `url_media`).
  - **NADA se borra en S3.** El rol de la Lambda no tiene `s3:DeleteObject` a propósito (las versiones
    no se borran); archivar solo escribe `archivada_en`. Un test revienta si algo llama `delete_*`.
  - **Los cambios de estado son comparar-y-cambiar en UNA sentencia** (`db.clases_*`): de dos subidas
    a la vez gana una. El que pierde recibe `estado_no_permite` (409).
  - **Cada subida lleva un TOKEN** (32 hex que fabrica el servidor, columna `subida_token`). `confirmar` y
    `cancelar` lo aceptan en el cuerpo: si viene y no es el de la subida vigente, 409 `subida_cambio` y no
    se toca la clase (la subida huérfana de otra pestaña no cancela ni confirma la nueva). Sin token
    siguen como siempre: la tarjeta que perdió su subida sí puede cancelarla.
  - **Ni URLs firmadas, ni ARNs, ni texto de nadie en logs ni en errores.** El log lleva el id de la
    clase y la transición; los errores, el catálogo de abajo (el `error` de la clase, un texto fijo).

Todos los errores son `HTTPException(status, {"codigo", "texto"})`, con el `texto` listo para mostrarse.
Las rutas de segmento fijo (en S4: `/costo`, `/palabras-clave`) se declaran ANTES de las de `/{id}`.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictInt, StrictStr

from pipeline import aula_skool, clases, db, grabaciones, media_sync, mp4_duracion
from server import auth, edicion_api

log = logging.getLogger("clases_admin")

_SIN_CACHE = {"Cache-Control": "no-store"}      # las respuestas con una URL firmada no se guardan

# ---------------------------------------------------------------------------
# el catálogo de errores: {codigo: (estado HTTP, texto para la persona)}

ERRORES: dict[str, tuple[int, str]] = {
    "no_admin": (403, "Solo para administradores"),
    "no_nube": (503, "Las clases viven en el servicio en AWS, no en tu computadora."),
    "no_disponible": (503, "Las clases no están disponibles ahora. Inténtalo en unos minutos."),
    "sin_s3": (503, "Las subidas a S3 no están disponibles en esta instalación."),
    "no_existe": (404, "Esa clase no existe."),
    "titulo_invalido": (422, f"Escribe un título de 1 a {clases.TITULO_MAX} caracteres."),
    "numero_invalido": (422, f"El número de la clase va de {clases.NUMERO_MIN} a {clases.NUMERO_MAX}."),
    "numero_repetido": (409, "Ya hay otra clase con ese número. Elige otro o archiva la otra."),
    "resumen_largo": (422, f"El «para qué sirve» pasa de {clases.RESUMEN_MAX} caracteres. Acórtalo un poco."),
    "fecha_invalida": (422, "La fecha tiene que ser real y venir como año-mes-día, por ejemplo 2026-03-12."),
    "liga_invalida": (422, "La liga tiene que empezar con https:// y apuntar a un sitio público, "
                           f"de {clases.LIGA_MAX} caracteres o menos, sin usuario ni contraseña."),
    "clave_invalida": (422, "No entendimos lo que mandaste. Recarga la página e inténtalo de nuevo."),
    "nombre_invalido": (422, "Ese nombre de archivo no sirve. Elige el archivo desde tu computadora."),
    "extension_no_soportada": (422, "Ese tipo de archivo no se puede subir. Usa un video "
                                    + ", ".join(clases.EXTENSIONES) + "."),
    "tipo_no_soportado": (422, "Ese tipo de video no se puede subir. Usa un video "
                               + ", ".join(clases.EXTENSIONES) + "."),
    "tamano_invalido": (422, "El tamaño del video no sirve: tiene que pesar entre 1 byte y 5 GB."),
    "video_vacio": (422, "El archivo que llegó a S3 está vacío. Cancela y vuelve a subir el video."),
    "estado_no_permite": (409, "Eso no se puede hacer con la clase tal como está ahora."),
    "subida_cambio": (409, "Esa subida ya no es la vigente: se empezó otra o se canceló. No se cambió nada."),
    "origen_liga": (409, "Esta clase es una liga: no lleva video que subir."),
    "archivo_no_esta": (404, "El video no llegó a S3. Cancela y vuelve a subirlo; si se cortó la "
                             "conexión, el PUT no terminó."),
    "s3_fallo": (502, "No pudimos hablar con S3 ahora. Inténtalo de nuevo en unos minutos."),
    "medir_fallo": (502, "No pudimos leer la duración del video. Inténtalo otra vez; si sigue, "
                         "revisa que el archivo sea un video que abra."),
    # Grabaciones
    "curso_invalido": (422, "Ese curso no está en la lista de familias del Aula."),
    "seccion_invalida": (422, "Esa carpeta del Aula de Skool no es una de las de este curso."),
    "curso_sin_aula": (409, "Este curso todavía no tiene lugar en el Aula de Skool: pide que lo "
                            "agreguen al mapa antes de procesar (así no se paga de más)."),
    "no_es_leccion": (409, "Esta clase no es una lección del Aula (no tiene curso)."),
    "sin_duracion": (409, "Primero mide el video: sin su duración no podemos calcular el costo."),
    "video_grande": (409, "El video pasa de 4 GB, el máximo que acepta Loom. Súbelo más ligero."),
    "costo_cambio": (409, "El costo cambió desde que lo viste. Revísalo y confirma otra vez."),
    "procesar_apagado": (503, "El procesamiento de grabaciones todavía no está encendido en este "
                              "entorno."),
    "post_no_pendiente": (409, "Este post no está esperando aprobación."),
    "texto_invalido": (422, f"El texto del post va de 1 a {grabaciones.POST_MAX} caracteres."),
    "usa_retirar": (409, "Esta clase está publicada: para quitarla usa «Retirar»."),
    "titulo_no_coincide": (422, "El título que escribiste no es el de la clase. No se retiró nada."),
    "no_publicada": (409, "Esta clase no está publicada: si no la quieres, archívala."),
    "ya_se_sustituye": (409, "Ya hay una clase nueva sustituyendo a esta. Termínala o archívala."),
    "curso_en_otra_familia": (409, "Ese curso ya está en otra familia. Para moverlo pídelo a quien "
                                   "mantiene el catálogo: cambiaría la ruta de los alumnos."),
}

# `nombre_invalido` es el mismo código que el del nombre del archivo; en «Curso nuevo» va con este texto
_NOMBRE_FAMILIA = (f"Escribe el nombre de la familia y el del curso, de 1 a {grabaciones.NOMBRE_MAX} "
                   "caracteres cada uno.")

# lo que se guarda en `clases.error` cuando medir falla: un texto fijo, jamás el mensaje de una excepción
_ERROR_MEDIR = "No pudimos leer la duración del video."


def falla(codigo: str, texto: str | None = None, **extras: Any) -> HTTPException:
    status, base = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto or base, **extras})


def _exigir_admin() -> None:
    """La dependencia DEL ROUTER. 403 si el token no trae el grupo `admin` (el middleware ya validó el
    token: sin él ni llega aquí); 503 si el estado no vive en Postgres (dev local con json)."""
    if not auth.es_admin():
        raise falla("no_admin")
    if not db.os_en_nube():
        raise falla("no_nube")


router = APIRouter(prefix="/api/admin/clases", tags=["clases-admin"],
                   dependencies=[Depends(_exigir_admin)])


# ---------------------------------------------------------------------------
# piezas comunes

class _Cuerpo(BaseModel):
    """Todo cuerpo rechaza campos que no conoce: una `key` o un precio de más es un 422."""
    model_config = ConfigDict(extra="forbid")


def _bd(fn: Callable, *args, **kwargs):
    """Una llamada a la base. Si falla por algo que no es un conflicto que el llamador espera (la
    tabla no existe porque falta `tools/db_migrate.py`, Aurora no responde) sale un 503 limpio, sin el
    mensaje de la excepción (trae rutas y nombres de infraestructura). El despertar de Aurora y los
    conflictos de número e id tienen su propio manejo."""
    try:
        return fn(*args, **kwargs)
    except (db.DespertandoError, db.ClaseNumeroRepetido, db.ClaseIdRepetido):
        raise
    except Exception as err:  # noqa: BLE001 — el mensaje no sale; solo la clase del error
        log.warning("clases: la base falló (%s)", type(err).__name__)
        raise falla("no_disponible") from None


def _validar(fn: Callable, *args):
    try:
        return fn(*args)
    except clases.ValorInvalido as err:
        raise falla(err.codigo) from None


def _id(clase_id: str) -> str:
    """El id de la ruta. Uno con otro formato no existe: ni se consulta."""
    if not clases.es_id(clase_id):
        raise falla("no_existe")
    return clase_id


def _viva(id_: str) -> dict:
    """La clase, o 404 si no existe o está archivada (lo único que se puede hacer con una archivada
    es verla, restaurarla o volver a archivarla)."""
    fila = _bd(db.clases_obtener, id_)
    if fila is None or fila["archivada_en"]:
        raise falla("no_existe")
    return fila


def _estado_no_permite(fila: dict) -> HTTPException:
    return falla("estado_no_permite", estado=fila["estado"])


def _subida_ajena(fila: dict, token: str | None) -> bool:
    """¿El `token` que mandó la web NO es el de la subida vigente? Solo cuenta mientras la clase está en
    `borrador` (la subida se canceló) o `subiendo` (se empezó otra): una vez `subido` el token ya no
    existe, y ahí `confirmar` sigue siendo idempotente y `cancelar` dice `estado_no_permite`. Sin token
    no hay nada que comparar."""
    return (token is not None and fila["estado"] in (clases.BORRADOR, clases.SUBIENDO)
            and fila.get("subida_token") != token)


def _tras_cas_fallido(id_: str, token: str | None = None) -> HTTPException:
    """El comparar-y-cambiar no devolvió fila. ¿Por qué? Se vuelve a leer SOLO para escoger el error:
    quien decidió fue la base."""
    fila = _bd(db.clases_obtener, id_)
    if fila is None or fila["archivada_en"]:
        return falla("no_existe")
    if _subida_ajena(fila, token):
        return falla("subida_cambio")
    return _estado_no_permite(fila)


def _token_de(body: "ConfirmarIn | CancelarIn | None") -> str | None:
    """El `token` opcional del cuerpo de confirmar/cancelar: ausente = None (como siempre); presente,
    tiene que ser una cadena de 32 hex."""
    if body is None or body.token is None:
        return None
    return _validar(clases.validar_token, body.token)


def _dynamo():
    """Grabaciones vive solo en DynamoDB (Aurora se va): con otro backend, 503 `no_nube`."""
    if db.os_backend() != "dynamo":
        raise falla("no_nube", "Las grabaciones solo funcionan con el OS en DynamoDB.")
    from pipeline.dynamo import clases as clases_d
    return clases_d


def _familias() -> list[dict]:
    if db.os_backend() != "dynamo":
        return []
    return _bd(_dynamo().familias_leer)


def _encendido() -> bool:
    """¿Hay worker de Grabaciones en este entorno? Lo dice la cola que el CDK le pasa al API."""
    return bool(os.getenv("GRABACIONES_COLA_URL"))


_NO_SE_ENCOLO = "No se pudo poner en la cola del worker. Reintenta."


def _encolar(id_: str, fila: dict, *, clase_a_error: bool = False) -> dict:
    """Le avisa al worker de Grabaciones que esta clase tiene trabajo. Si la cola no contesta, la
    operación queda en `error` (con su paso y un texto fijo) para que Reintentar sirva, en vez de
    quedarse «procesando» para siempre. Devuelve la clase como queda."""
    from pipeline import jobs
    try:
        jobs.encolar_grabacion(id_)
        return fila
    except Exception as err:  # noqa: BLE001
        log.error("clase %s: no se encoló (%s)", id_, type(err).__name__)
    op = dict(fila.get("operacion") or {})
    if not op:
        return fila
    pasos = [dict(p) for p in op.get("pasos") or []]
    for p in pasos:
        if p.get("estado") in (grabaciones.PENDIENTE, grabaciones.EN_CURSO):
            p.update(estado=grabaciones.ERROR, error=_NO_SE_ENCOLO)
            break
    nueva_op = dict(op, pasos=pasos, estado=grabaciones.OP_ERROR,
                    actualizada=db._creado_iso(_dynamo()._ahora()))
    cambios = {"estado": clases.ERROR, "error": _NO_SE_ENCOLO} if clase_a_error else {}
    try:
        guardada = _dynamo().grabacion_guardar(id_, antes=op.get("actualizada"), operacion=nueva_op,
                                               cambios=cambios)
    except Exception as err:  # noqa: BLE001
        log.error("clase %s: tampoco se marcó el error (%s)", id_, type(err).__name__)
        guardada = None
    return guardada or fila


def _anotar(id_: str, accion: str, **detalle) -> None:
    """Una línea del historial. Si falla no tumba la acción (ya se hizo): solo se registra la clase
    del error."""
    try:
        _dynamo().historial_anotar(id_, {"accion": accion, "por": db.usuario_actual(), **detalle})
    except Exception as err:  # noqa: BLE001
        log.warning("clase %s: no se anotó el historial (%s)", id_, type(err).__name__)


def _bucket() -> None:
    if not os.getenv("MEDIA_BUCKET"):
        raise falla("sin_s3")


def _publica(f: dict, familias: list[dict] | None = None) -> dict:
    """La clase como la ve la web. NO lleva `video_key` (la clave de S3 es del servidor). Con `curso`
    lleva además lo de Grabaciones (contrato v1)."""
    indice = None
    if f["indice_version"]:
        indice = {"version": f["indice_version"], "modelo": f["indice_modelo"],
                  "trozos": f["trozos_n"], "en": f["indexada_en"]}
    return {
        "id": f["id"], "numero": f["numero"], "titulo": f["titulo"], "resumen": f["resumen"],
        "grabada_en": f["grabada_en"], "origen": f["origen"],
        "nombre_original": f["nombre_original"], "liga": f["liga"], "bytes": f["bytes"],
        "duracion_s": f["duracion_s"], "estado": f["estado"],
        "paso": grabaciones.paso_actual(f.get("operacion")), "error": f["error"],
        "publicada": f["publicada"], "indice": indice, "creado": f["creado"],
        "actualizado": f["actualizado"], "archivada_en": f["archivada_en"],
        # Grabaciones (None en las clases de S1, que no tienen curso)
        "leccion_id": f.get("leccion_id"), "curso": f.get("curso"),
        "familia": grabaciones.familia_de(f.get("curso"), familias if familias is not None
                                          else (_familias() if f.get("curso") else [])),
        "orden": f["numero"] if f.get("curso") else None,
        "loom": f.get("loom"), "version": f.get("version"), "sustituye": f.get("sustituye"),
        "post": f.get("post"), "operacion": f.get("operacion"),
        # G4: la carpeta del Aula de Skool elegida al subir (None = la fija del curso) y su página
        "seccion": f.get("seccion"), "aula": f.get("aula"),
    }


def _clase(f: dict) -> dict:
    return {"clase": _publica(f)}


# ---------------------------------------------------------------------------
# lista y alta (rutas de la raíz: sin parámetros, van primero)

@router.get("")
def listar(archivadas: bool = False):
    filas = _bd(db.clases_listar, archivadas)
    familias = _familias()
    return {"clases": [_publica(f, familias) for f in filas], "familias": familias,
            "limites": dict(clases.limites(), max_bytes_grabacion=grabaciones.MAX_BYTES),
            "secciones_aula": _secciones_aula()}


def _secciones_aula() -> dict[str, list[dict]]:
    """G4: los cursos donde la carpeta del Aula de Skool se elige al subir, con sus opciones
    ({curso: [{id, titulo}]}). Sin el mapa (no debería), ninguno: la lección va a la fija."""
    try:
        return aula_skool.opciones()
    except (OSError, ValueError, KeyError) as err:
        log.warning("clases: sin el mapa del Aula de Skool (%s)", type(err).__name__)
        return {}


class FamiliaIn(_Cuerpo):
    familia: StrictStr
    curso: StrictStr


@router.post("/familias")
def familia_curso(body: FamiliaIn):
    """«Curso nuevo»: agrega `curso` a `familia` (y crea la familia, al final, si no existe). Si ya
    estaba ahí no cambia nada. No toca Loom: la carpeta del curso nace con la primera lección."""
    d = _dynamo()

    def cambio(actuales):
        try:
            return grabaciones.agregar_curso(actuales, body.familia, body.curso)
        except grabaciones.NombreInvalido:
            raise falla("nombre_invalido", _NOMBRE_FAMILIA) from None
        except grabaciones.CursoEnOtraFamilia as err:
            raise falla("curso_en_otra_familia", familia=err.familia) from None

    try:
        familias = d.familias_cambiar(cambio)
    except HTTPException:
        raise
    except Exception as err:  # noqa: BLE001 — como `_bd`: sin el mensaje de la excepción
        log.warning("clases: las familias fallaron (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    return {"familias": familias}


class CrearIn(_Cuerpo):
    clave: StrictStr
    numero: StrictInt
    titulo: StrictStr
    resumen: StrictStr | None = None
    grabada_en: StrictStr | None = None
    origen: Literal["archivo", "liga"]
    liga: StrictStr | None = None
    curso: StrictStr | None = None          # Grabaciones: una lección del Aula (numero = lugar en él)
    seccion: StrictStr | None = None        # G4: la carpeta del Aula de Skool (solo cursos con opciones)


@router.post("", status_code=201)
def crear(body: CrearIn):
    clave = _validar(clases.validar_clave, body.clave)
    titulo = _validar(clases.validar_titulo, body.titulo)
    numero = _validar(clases.validar_numero, body.numero)
    resumen = _validar(clases.validar_resumen, body.resumen)
    grabada_en = _validar(clases.validar_fecha, body.grabada_en)
    if body.origen == "liga":
        if body.liga is None:
            raise falla("liga_invalida")
        liga = _validar(clases.validar_liga, body.liga)
    else:
        if body.liga is not None:
            raise falla("liga_invalida", "Una clase con archivo no lleva liga.")
        liga = None
    crear_fn, extra = db.clases_crear, {}
    if body.curso is not None:
        if body.curso not in grabaciones.cursos(_familias()):
            raise falla("curso_invalido")
        crear_fn, extra = _dynamo().leccion_crear, {"curso": body.curso}
        try:
            seccion = aula_skool.validar_seccion(body.curso, body.seccion)
        except aula_skool.SeccionInvalida:
            raise falla("seccion_invalida") from None
        if seccion:
            extra["extra"] = {"seccion": seccion}
    elif body.seccion is not None:
        raise falla("seccion_invalida")
    for _ in range(3):
        try:
            fila, creada = _bd(crear_fn, id_=clases.id_nuevo(), clave=clave, numero=numero,
                               titulo=titulo, resumen=resumen, grabada_en=grabada_en,
                               origen=body.origen, liga=liga, creado_por=db.usuario_actual(), **extra)
        except db.ClaseNumeroRepetido:
            raise falla("numero_repetido") from None
        except db.ClaseIdRepetido:
            continue
        log.info("clase %s: %s", fila["id"], "creada" if creada else "ya existía (misma clave)")
        return _clase(fila)
    raise falla("no_disponible")


class EditarIn(_Cuerpo):
    numero: StrictInt | None = None
    titulo: StrictStr | None = None
    resumen: StrictStr | None = None
    grabada_en: StrictStr | None = None
    liga: StrictStr | None = None


@router.patch("/{clase_id}")
def editar(clase_id: str, body: EditarIn):
    id_ = _id(clase_id)
    cambios: dict[str, Any] = {}
    enviados = body.model_fields_set
    if "numero" in enviados:
        cambios["numero"] = _validar(clases.validar_numero, body.numero)
    if "titulo" in enviados:
        cambios["titulo"] = _validar(clases.validar_titulo, body.titulo)
    if "resumen" in enviados:
        cambios["resumen"] = _validar(clases.validar_resumen, body.resumen)
    if "grabada_en" in enviados:
        cambios["grabada_en"] = _validar(clases.validar_fecha, body.grabada_en)
    if "liga" in enviados:
        cambios["liga"] = _validar(clases.validar_liga, body.liga)
    actual = _viva(id_)
    if "liga" in cambios and actual["origen"] != "liga":
        raise falla("liga_invalida", "Una clase con archivo no lleva liga.")
    if not cambios:
        return _clase(actual)
    try:
        fila = _bd(db.clases_editar, id_, cambios)
    except db.ClaseNumeroRepetido:
        raise falla("numero_repetido") from None
    if fila is None:
        # la base no cambió nada: la archivaron en el medio, o ese número ya es de otra clase viva
        otra = _bd(db.clases_obtener, id_)
        if otra is None or otra["archivada_en"]:
            raise falla("no_existe")
        raise falla("numero_repetido")
    log.info("clase %s: editada", id_)
    return _clase(fila)


# ---------------------------------------------------------------------------
# subir el video: subida → (el navegador hace el PUT a S3) → confirmar → medir

class SubidaIn(_Cuerpo):
    archivo: StrictStr
    content_type: StrictStr
    bytes: StrictInt


@router.post("/{clase_id}/subida")
def subida(clase_id: str, body: SubidaIn):
    """Da la URL del PUT. La clave de S3 la decide el servidor: `clases/<id>/video.<ext>` con la
    extensión de una lista cerrada; el nombre del archivo solo se guarda para mostrarlo. Responde
    además el `token` de ESTA subida (32 hex): la web lo devuelve en `confirmar` y `cancelar`."""
    id_ = _id(clase_id)
    ext, nombre = _validar(clases.validar_archivo, body.archivo)
    tipo = _validar(clases.validar_content_type, body.content_type)
    _validar(clases.validar_tamano_declarado, body.bytes)
    _bucket()
    key = clases.clave_video(id_, ext)
    token = clases.token_nuevo()
    if _bd(db.clases_a_subiendo, id_, key, nombre, body.bytes, token) is None:
        fila = _bd(db.clases_obtener, id_)
        if fila is None or fila["archivada_en"]:
            raise falla("no_existe")
        if fila["origen"] != "archivo":
            raise falla("origen_liga")
        raise _estado_no_permite(fila)
    try:
        url = media_sync.url_subida(key, tipo, clases.PRESIGN_S)
    except Exception as err:  # noqa: BLE001 — sin el mensaje: puede traer la firma
        log.warning("clase %s: no se pudo firmar la subida (%s)", id_, type(err).__name__)
        url = None
    if not url:
        _bd(db.clases_cancelar, id_, token)   # la clase no se queda en `subiendo` sin URL (y solo esta subida)
        raise falla("s3_fallo")
    log.info("clase %s: borrador → subiendo", id_)
    return JSONResponse({"url": url, "content_type": tipo, "expira_s": clases.PRESIGN_S, "token": token},
                        headers=_SIN_CACHE)


class ConfirmarIn(_Cuerpo):
    nombre: StrictStr | None = None
    token: StrictStr | None = None


class CancelarIn(_Cuerpo):
    token: StrictStr | None = None


def _cabecera(key: str) -> dict:
    """El HEAD del video en S3: 404 si no está, 502 si S3 no contestó."""
    try:
        cab = media_sync.cabecera(key)
    except Exception as err:  # noqa: BLE001 — red, credenciales: no es «no está»
        log.warning("cabecera %s: S3 falló (%s)", key, type(err).__name__)
        raise falla("s3_fallo") from None
    if cab is None:
        raise falla("archivo_no_esta")
    return cab


@router.post("/{clase_id}/confirmar")
def confirmar(clase_id: str, body: ConfirmarIn | None = None):
    """subiendo → subido, tras mirar el objeto en S3 (HEAD): que exista, que no esté vacío, que sea
    de un tipo de la lista y que pese lo mismo que se declaró al pedir la subida. No mide, no procesa
    y no llama a ningún proveedor. Confirmar una clase ya `subido` devuelve la clase (doble clic).

    Con `token` (el que dio `/subida`), solo confirma la subida vigente: si no lo es, 409 `subida_cambio`
    ANTES de mirar S3 (la clave del objeto es la misma para todas las subidas de la clase, así que el
    HEAD de una subida vieja no dice nada de la nueva)."""
    id_ = _id(clase_id)
    token = _token_de(body)
    _bucket()
    fila = _viva(id_)
    if fila["origen"] != "archivo":
        raise falla("origen_liga")
    if fila["estado"] == clases.SUBIDO:
        return _clase(fila)
    if _subida_ajena(fila, token):
        raise falla("subida_cambio")
    if fila["estado"] != clases.SUBIENDO or not fila["video_key"] or fila["bytes"] is None:
        raise _estado_no_permite(fila)
    cab = _cabecera(fila["video_key"])
    if cab["bytes"] <= 0:
        raise falla("video_vacio")
    if clases.tipo_de_cabecera(cab["content_type"]) not in clases.CONTENT_TYPES:
        raise falla("tipo_no_soportado")
    if cab["bytes"] > clases.MAX_BYTES or cab["bytes"] != fila["bytes"]:
        raise falla("tamano_invalido", "El video que llegó a S3 no pesa lo que dijiste al subirlo. "
                                       "Cancela y vuelve a subirlo.")
    nombre = clases.nombre_para_mostrar(body.nombre) if body else None
    nueva = _bd(db.clases_confirmar, id_, fila["video_key"], fila["bytes"], cab["bytes"], nombre, token)
    if nueva is None:
        otra = _viva(id_)                    # otra pestaña llegó antes: si ya quedó `subido`, es lo mismo
        if otra["estado"] == clases.SUBIDO and otra["video_key"] == fila["video_key"]:
            return _clase(otra)
        if _subida_ajena(otra, token):
            raise falla("subida_cambio")
        raise _estado_no_permite(otra)
    log.info("clase %s: subiendo → subido", id_)
    return _clase(nueva)


def _medir(key: str, bytes_: int | None = None) -> dict | None:
    """La duración del video de `key`. Devuelve `{"duracion_s", …}` o None.

    Primero lee SOLO el índice del MP4/MOV (la caja `moov`) con unas pocas lecturas por rango a S3
    (`pipeline/mp4_duracion.py`): no depende del tamaño del video ni de dónde quedó el índice (las
    grabaciones de OBS o Zoom lo dejan al final, y ffprobe no terminaba a tiempo con uno de 678.8 MB,
    9-dic-2026). Si eso no da (otro formato, un MP4 fragmentado, un índice roto), ffprobe como antes.

    ffprobe va sobre una URL firmada de S3 (8 s, un reintento): el `_medir` de la edición, que ya
    redacta la firma antes de loguear.

    `seguro=True`: este archivo lo subió una persona, y ffprobe elige el lector por el CONTENIDO (un
    «.mp4» que es un MPD de DASH le haría pedir URLs a la red interna desde la Lambda). Se le dice qué
    lector usar (`-f mov,mp4`, lo que frena a DASH) y qué protocolos puede abrir (`-protocol_whitelist
    https,tls,tcp,crypto`, la segunda capa); el editor, que mide otras cosas, sigue como estaba."""
    if bytes_:
        med = _medir_indice(key, bytes_)
        if med:
            return med
    return edicion_api._medir(key, seguro=True)


def _medir_indice(key: str, bytes_: int) -> dict | None:
    lecturas = [0]

    def leer(inicio: int, n: int) -> bytes:
        lecturas[0] += 1
        return media_sync.leer_rango(key, inicio, n)
    try:
        med = mp4_duracion.medir(leer, int(bytes_))
    except Exception as err:  # noqa: BLE001 — sin el índice, ffprobe; el mensaje puede traer la llave
        log.warning("medir %s: no se leyó el índice (%s); sigue ffprobe", key, type(err).__name__)
        return None
    if med is None:
        log.info("medir %s: el índice no dio la duración (%d lecturas); sigue ffprobe", key,
                 lecturas[0])
        return None
    log.info("medir %s: %.1f s por el índice (%d lecturas)", key, med["duracion_s"], lecturas[0])
    return med


@router.post("/{clase_id}/medir")
def medir(clase_id: str):
    id_ = _id(clase_id)
    _bucket()
    fila = _viva(id_)
    if fila["origen"] != "archivo":
        raise falla("origen_liga")
    if fila["estado"] != clases.SUBIDO or not fila["video_key"]:
        raise _estado_no_permite(fila)
    med = _medir(fila["video_key"], fila.get("bytes"))
    if not med or not med.get("duracion_s"):
        _bd(db.clases_medida_fallo, id_, fila["video_key"], _ERROR_MEDIR)
        log.warning("clase %s: no se pudo medir", id_)
        raise falla("medir_fallo")
    nueva = _bd(db.clases_medida, id_, fila["video_key"], float(med["duracion_s"]))
    if nueva is None:
        raise _tras_cas_fallido(id_)
    log.info("clase %s: medida (%.1f s)", id_, nueva["duracion_s"])
    return _clase(nueva)


@router.post("/{clase_id}/cancelar")
def cancelar(clase_id: str, body: CancelarIn | None = None):
    """subiendo → borrador. Con `token`, solo cancela la subida vigente (409 `subida_cambio` si no lo
    es y no toca nada); sin él, cancela la que haya: así la tarjeta que perdió su subida puede soltarla."""
    id_ = _id(clase_id)
    token = _token_de(body)
    nueva = _bd(db.clases_cancelar, id_, token)
    if nueva is None:
        raise _tras_cas_fallido(id_, token)
    log.info("clase %s: subiendo → borrador", id_)
    return _clase(nueva)


# ---------------------------------------------------------------------------
# ver, archivar, restaurar

@router.get("/{clase_id}/video")
def video(clase_id: str):
    """La vista previa del dueño: una URL FIRMADA de S3 de 2 horas (`url_firmada`, no `url_media`: así
    el CDN nunca puede quedar en medio aunque alguien agregara `clases/` a su lista por error). Sirve
    también para una clase archivada: el dueño puede mirarla antes de restaurarla."""
    id_ = _id(clase_id)
    fila = _bd(db.clases_obtener, id_)
    if fila is None:
        raise falla("no_existe")
    if (fila["origen"] != "archivo" or not fila["video_key"]
            or fila["estado"] not in clases.ESTADOS_CON_VIDEO):
        raise falla("no_existe", "Esta clase todavía no tiene un video para ver.")
    _bucket()
    url = media_sync.url_firmada(fila["video_key"], clases.VISTA_S)
    if not url:
        raise falla("s3_fallo")
    return JSONResponse({"url": url, "expira_s": clases.VISTA_S}, headers=_SIN_CACHE)


@router.delete("/{clase_id}")
def archivar(clase_id: str):
    """Borrado SUAVE: solo escribe `archivada_en`. No toca S3 (el rol no puede borrar) ni cambia el
    estado. Archivar una ya archivada también responde ok."""
    id_ = _id(clase_id)
    fila = _bd(db.clases_obtener, id_)
    if fila is not None and fila.get("curso") and fila["publicada"] and not fila["archivada_en"]:
        raise falla("usa_retirar")
    if not _bd(db.clases_archivar, id_):
        raise falla("no_existe")
    log.info("clase %s: archivada", id_)
    return {"ok": True}


@router.post("/{clase_id}/restaurar")
def restaurar(clase_id: str):
    id_ = _id(clase_id)
    try:
        nueva = _bd(db.clases_restaurar, id_)
    except db.ClaseNumeroRepetido:
        raise falla("numero_repetido") from None
    if nueva is not None:
        log.info("clase %s: restaurada", id_)
        return _clase(nueva)
    fila = _bd(db.clases_obtener, id_)
    if fila is None:
        raise falla("no_existe")
    if fila["archivada_en"] is None:
        return _clase(fila)                  # ya estaba viva: restaurar es idempotente
    raise falla("numero_repetido", "Otra clase viva ya tiene ese número. Cámbiale el número a "
                                   "la otra o archívala, y vuelve a restaurar esta.")


# ---------------------------------------------------------------------------
# Grabaciones (contrato v1 de docs/AULA-GRABACIONES.md). Solo DynamoDB. El API crea la operación y la
# enseña; el worker de Grabaciones la avanza (transcribir, RAG, Loom, post). Nada de aquí llama a un
# proveedor.

def _leccion(id_: str) -> dict:
    """La clase VIVA y con curso (una lección del Aula), o el error que toque."""
    fila = _viva(id_)
    if not fila.get("curso"):
        raise falla("no_es_leccion")
    return fila


def _historial(id_: str) -> list[dict]:
    """El historial de la clase con el correo de quien hizo cada cosa (en pantalla, nunca en el log)."""
    filas = _bd(_dynamo().historial, id_)
    from pipeline.dynamo import panel
    try:
        correos = panel.correos_de([f.get("por") for f in filas])
    except Exception as err:  # noqa: BLE001 — sin correos el historial sigue sirviendo
        log.warning("clase %s: no se leyeron los correos del historial (%s)", id_, type(err).__name__)
        correos = {}
    for f in filas:
        quien = correos.get(f.get("por")) or {}
        f["por_correo"] = quien.get("correo")
        f["por_nombre"] = quien.get("nombre")
    return filas


@router.get("/{clase_id}")
def una(clase_id: str):
    id_ = _id(clase_id)
    _dynamo()
    fila = _bd(db.clases_obtener, id_)
    if fila is None:
        raise falla("no_existe")
    return {"clase": _publica(fila), "historial": _historial(id_)}


class ProcesarIn(_Cuerpo):
    confirmar: StrictBool = False
    costo_visto_usd: StrictFloat | StrictInt | None = None


@router.post("/{clase_id}/procesar")
def procesar(clase_id: str, body: ProcesarIn):
    """Sin `confirmar`: el ENSAYO (el costo; no cambia nada). Con `confirmar` y el costo que vio el admin:
    subido → procesando con la operación nueva, o error → procesando con la misma operación (Reintentar:
    sigue desde el paso que falló y no vuelve a pagar lo hecho)."""
    id_ = _id(clase_id)
    d = _dynamo()
    fila = _leccion(id_)
    if fila["origen"] != "archivo":
        raise falla("origen_liga")
    if fila["estado"] not in (clases.SUBIDO, clases.ERROR):
        raise _estado_no_permite(fila)
    if not fila["duracion_s"]:
        raise falla("sin_duracion")
    if (fila["bytes"] or 0) > grabaciones.MAX_BYTES:
        raise falla("video_grande")
    tipo = grabaciones.SUSTITUIR if fila.get("sustituye") else grabaciones.NUEVA
    reintento = fila["estado"] == clases.ERROR and fila.get("operacion")
    con_aula = not reintento or any(p["paso"] == "subir_aula" for p in fila["operacion"]["pasos"])
    if con_aula and not aula_skool.tiene_lugar(fila.get("curso")):
        raise falla("curso_sin_aula")             # G4: antes de pagar transcripción, resumen y Loom
    costo = grabaciones.costo(fila["duracion_s"], tipo=tipo)
    if not body.confirmar:
        return JSONResponse({"clase": _publica(fila), "costo": costo, "reintento": bool(reintento)},
                            headers=_SIN_CACHE)
    if body.costo_visto_usd is None or not grabaciones.mismo_costo(body.costo_visto_usd,
                                                                   costo["estimado_usd"]):
        raise falla("costo_cambio", costo=costo)
    if not _encendido():
        raise falla("procesar_apagado")
    ahora = db._creado_iso(d._ahora())
    if reintento:
        op = grabaciones.reintentar(fila["operacion"], ahora=ahora)
    else:
        op = grabaciones.operacion_nueva(tipo, creada_por=db.usuario_actual(), ahora=ahora,
                                         costo=dict(costo, visto_usd=body.costo_visto_usd))
    nueva = _bd(d.clases_a_procesando, id_, op)
    if nueva is None:
        raise _tras_cas_fallido(id_)
    nueva = _encolar(id_, nueva, clase_a_error=True)
    _anotar(id_, "reintentar" if reintento else "procesar", costo_usd=costo["estimado_usd"])
    log.info("clase %s: → procesando (%s)", id_, op["tipo"])
    return JSONResponse(_clase(nueva), status_code=202)


class AprobarIn(_Cuerpo):
    texto: StrictStr | None = None
    omitir: StrictBool = False


@router.post("/{clase_id}/aprobar")
def aprobar(clase_id: str, body: AprobarIn):
    """El post que redactó el worker: el admin lo edita y lo aprueba (lo publica StickyHive), u omite
    el post. El post no bloquea la clase: ya está en línea."""
    id_ = _id(clase_id)
    d = _dynamo()
    fila = _leccion(id_)
    post = fila.get("post") or {}
    if post.get("estado") != grabaciones.POR_APROBAR:
        raise falla("post_no_pendiente")
    if body.omitir == (body.texto is not None):
        raise falla("texto_invalido", "Manda el texto del post o «omitir», no los dos.")
    if body.omitir:
        nuevo = dict(post, estado=grabaciones.POST_OMITIDO)
    else:
        try:
            texto = grabaciones.validar_texto_post(body.texto)
        except grabaciones.TextoInvalido:
            raise falla("texto_invalido") from None
        if not _encendido():
            raise falla("procesar_apagado")
        nuevo = dict(post, estado=grabaciones.PUBLICANDO, texto=texto)
    fila = _bd(d.clases_post, id_, nuevo, grabaciones.POR_APROBAR)
    if fila is None:
        raise falla("post_no_pendiente")
    if _encendido():                 # publicar u omitir: el worker cierra `publicar_post`
        fila = _encolar(id_, fila)
    _anotar(id_, "omitir_post" if body.omitir else "aprobar_post")
    log.info("clase %s: post %s", id_, nuevo["estado"])
    return JSONResponse(_clase(fila), status_code=202)


class SustituirIn(_Cuerpo):
    clave: StrictStr
    titulo: StrictStr | None = None


@router.post("/{clase_id}/sustituir", status_code=201)
def sustituir(clase_id: str, body: SustituirIn):
    """Crea la clase NUEVA (en borrador, mismo curso y lugar) que sustituirá a esta. Sigue el flujo de
    siempre (subida, confirmar, medir, procesar); la vieja sigue en línea hasta el paso `cambio`."""
    id_ = _id(clase_id)
    d = _dynamo()
    clave = _validar(clases.validar_clave, body.clave)
    titulo = _validar(clases.validar_titulo, body.titulo) if body.titulo is not None else None
    vieja = _leccion(id_)
    if not vieja["publicada"]:
        raise falla("no_publicada", "Solo se sustituye una clase publicada.")
    previa = _bd(d.por_clave, clave)
    if previa is not None:                        # doble clic: la que ya se creó con esta clave
        return _clase(previa)
    otra = _bd(d.sustituta_de, id_)
    if otra is not None:
        raise falla("ya_se_sustituye", sustituta=otra["id"])
    for _ in range(3):
        try:
            fila, creada = _bd(d.leccion_crear, id_=clases.id_nuevo(), clave=clave,
                               numero=vieja["numero"], titulo=titulo or vieja["titulo"],
                               resumen=vieja["resumen"], grabada_en=None, origen="archivo", liga=None,
                               creado_por=db.usuario_actual(), curso=vieja["curso"],
                               leccion_id=vieja.get("leccion_id"), sustituye=id_,
                               extra={"version": int(vieja.get("version") or 1) + 1,
                                      **({"seccion": vieja["seccion"]} if vieja.get("seccion")
                                         else {})})
        except db.ClaseIdRepetido:
            continue
        if creada:
            _anotar(id_, "sustituir", nueva=fila["id"])
            log.info("clase %s: la sustituirá %s", id_, fila["id"])
        return _clase(fila)
    raise falla("no_disponible")


class RetirarIn(_Cuerpo):
    titulo: StrictStr


@router.post("/{clase_id}/retirar")
def retirar(clase_id: str, body: RetirarIn):
    """Confirmación fuerte: el título exacto. La clase deja de servirse AL MOMENTO (no publicada y
    archivada) y queda la operación de retiro (RAG, post, Loom) para el worker. Su transcripción y su
    resumen se quedan: volver a subirla saldría barato."""
    id_ = _id(clase_id)
    d = _dynamo()
    fila = _leccion(id_)
    if not fila["publicada"]:
        raise falla("no_publicada")
    if not grabaciones.mismo_titulo(body.titulo, fila["titulo"]):
        raise falla("titulo_no_coincide")
    post = fila.get("post") or {}
    omitidos = tuple(p for p, falta in (("borrar_post", not post.get("liga")),
                                        ("retirar_loom", not (fila.get("loom") or {}).get("url")),
                                        ("retirar_aula", not (fila.get("aula") or {}).get("pagina")))
                     if falta)
    op = grabaciones.operacion_nueva(grabaciones.RETIRAR, creada_por=db.usuario_actual(),
                                     ahora=db._creado_iso(d._ahora()), hechos=("ocultar",),
                                     omitidos=omitidos)
    nueva = _bd(d.clases_retirar, id_, op)
    if nueva is None:
        actual = _bd(db.clases_obtener, id_)
        if actual is None or actual["archivada_en"]:
            raise falla("no_existe")
        raise falla("no_publicada")
    if _encendido():                 # sin worker, el retiro queda anotado y se corre al encenderlo
        nueva = _encolar(id_, nueva)
    _anotar(id_, "retirar")
    log.info("clase %s: retirada", id_)
    return JSONResponse(_clase(nueva), status_code=202)
