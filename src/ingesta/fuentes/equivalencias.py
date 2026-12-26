"""
equivalencias.py

Diccionario versionado de equivalencias entre un nombre de fármaco y su principio
activo de RxNorm (tarea 1.1, decisión D5). Solo usa la biblioteca estándar.

Formato en data/diccionarios/rxnorm/ (config.RXNORM_EQUIVALENCIAS):
- equivalencias_<0-f>.tsv (16 ficheros): columnas huella, campo, rxcui_pa, metodo.
  La huella es el sha256 (UTF-8) de la clave, con los primeros
  config.RXNORM_HUELLA_HEX caracteres hexadecimales; su primer carácter decide el
  fichero. La grafía de la clave no se versiona, solo su huella.
- unidades.tsv: columnas rxcui_pa y unidad (los IN, ordenados y unidos por « / »).
- meta.json: versión de RxNorm, fecha y sha256 de cada fichero.

Todo es determinista byte a byte: filas ordenadas, saltos de línea «\\n», UTF-8
sin BOM y JSON con claves ordenadas. Los datos de RxNorm vienen de una API
externa, así que cada fila se valida y una malformada se rechaza (ValueError).
Dos claves distintas con la misma huella son una colisión y también un error.
"""

import hashlib
import json
import re
from pathlib import Path

import config

CABECERA_EQUIVALENCIAS = ("huella", "campo", "rxcui_pa", "metodo")
CABECERA_UNIDADES = ("rxcui_pa", "unidad")
SEPARADOR_UNIDAD = " / "
NOMBRE_UNIDADES = "unidades.tsv"
NOMBRE_META = "meta.json"
HEX = "0123456789abcdef"

_RE_HUELLA = re.compile(r"^[0-9a-f]+$")
_RE_ETIQUETA = re.compile(r"^[a-z][a-z0-9_]*$")
_RE_RXCUI = re.compile(r"^[0-9]+$")
_RE_FECHA = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def huella(clave):
    """Huella de una clave: sha256 de su UTF-8, primeros RXNORM_HUELLA_HEX hex."""
    if not isinstance(clave, str) or clave == "":
        raise ValueError("La clave tiene que ser una cadena no vacía")
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()[: config.RXNORM_HUELLA_HEX]


def nombre_fichero(una_huella):
    """Fichero de equivalencias que le toca a una huella (por su primer carácter)."""
    return f"equivalencias_{una_huella[0]}.tsv"


def _nombres_ficheros():
    return [f"equivalencias_{h}.tsv" for h in HEX] + [NOMBRE_UNIDADES]


def _sin_control(texto):
    return not any(c in texto for c in "\t\n\r")


def _validar_fila(huella_, campo, rxcui_pa, metodo):
    if not (_RE_HUELLA.match(huella_) and len(huella_) == config.RXNORM_HUELLA_HEX):
        raise ValueError(f"Huella malformada: {huella_!r}")
    if not _RE_ETIQUETA.match(campo):
        raise ValueError(f"Campo malformado: {campo!r}")
    if not _RE_RXCUI.match(rxcui_pa):
        raise ValueError(f"rxcui_pa malformado: {rxcui_pa!r}")
    if not _RE_ETIQUETA.match(metodo):
        raise ValueError(f"Método malformado: {metodo!r}")


def _validar_unidad(rxcui_pa, unidad):
    if not _RE_RXCUI.match(rxcui_pa):
        raise ValueError(f"rxcui_pa malformado en unidades: {rxcui_pa!r}")
    if not unidad or not _sin_control(unidad) or unidad != unidad.strip():
        raise ValueError(f"Unidad malformada para {rxcui_pa}")


def unir_unidad(nombres_in):
    """Une los nombres de los IN, ordenados, por « / »."""
    nombres = sorted(set(nombres_in))
    if not nombres:
        raise ValueError("Una unidad necesita al menos un IN")
    return SEPARADOR_UNIDAD.join(nombres)


def _sha256_bytes(datos):
    return hashlib.sha256(datos).hexdigest()


def _tsv(cabecera, filas):
    lineas = ["\t".join(cabecera)] + ["\t".join(f) for f in filas]
    return ("\n".join(lineas) + "\n").encode("utf-8")


def _comprobar_tamano(nombre, datos):
    tope = config.RXNORM_FICHERO_MAX_KB * 1024
    if len(datos) > tope:
        raise ValueError(
            f"{nombre} pesa {len(datos)} bytes y el tope es {tope} "
            f"(rxnorm.fichero_max_kb)"
        )


def escribir(directorio, equivalencias, unidades, version_rxnorm, fecha):
    """
    Escribe el diccionario completo y devuelve el meta.

    equivalencias: iterable de (clave, campo, rxcui_pa, metodo); la clave se
    convierte en huella y no se escribe.
    unidades: dict rxcui_pa -> iterable de nombres de IN.
    """
    if not isinstance(version_rxnorm, str) or not _sin_control(version_rxnorm) or not version_rxnorm:
        raise ValueError("Versión de RxNorm malformada")
    if not isinstance(fecha, str) or not _RE_FECHA.match(fecha):
        raise ValueError("La fecha tiene que ser AAAA-MM-DD")

    claves = {}  # huella -> clave que la produjo
    filas = {}  # (huella, campo) -> (rxcui_pa, metodo)
    for clave, campo, rxcui_pa, metodo in equivalencias:
        h = huella(clave)
        _validar_fila(h, campo, rxcui_pa, metodo)
        if claves.setdefault(h, clave) != clave:
            raise ValueError(f"Colisión de huella {h} entre dos claves distintas")
        valor = (rxcui_pa, metodo)
        if filas.setdefault((h, campo), valor) != valor:
            raise ValueError(f"Dos valores distintos para la misma clave y campo ({h}, {campo})")

    por_fichero = {h: [] for h in HEX}
    for (h, campo), (rxcui_pa, metodo) in sorted(filas.items()):
        por_fichero[h[0]].append((h, campo, rxcui_pa, metodo))

    filas_unidades = []
    for rxcui_pa in sorted(unidades):
        unidad = unir_unidad(unidades[rxcui_pa])
        _validar_unidad(rxcui_pa, unidad)
        filas_unidades.append((rxcui_pa, unidad))

    contenidos = {f"equivalencias_{h}.tsv": _tsv(CABECERA_EQUIVALENCIAS, por_fichero[h]) for h in HEX}
    contenidos[NOMBRE_UNIDADES] = _tsv(CABECERA_UNIDADES, filas_unidades)
    for nombre, datos in contenidos.items():
        _comprobar_tamano(nombre, datos)

    meta = {
        "version_rxnorm": version_rxnorm,
        "fecha": fecha,
        "huella_hex": config.RXNORM_HUELLA_HEX,
        "sha256": {n: _sha256_bytes(d) for n, d in sorted(contenidos.items())},
    }
    destino = Path(directorio)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, datos in contenidos.items():
        (destino / nombre).write_bytes(datos)
    texto_meta = json.dumps(meta, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    (destino / NOMBRE_META).write_bytes(texto_meta.encode("utf-8"))
    return meta


def _leer_tsv(ruta, cabecera):
    datos = ruta.read_bytes()
    _comprobar_tamano(ruta.name, datos)
    try:
        texto = datos.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"{ruta.name} no es UTF-8") from e
    if "\r" in texto or (texto and not texto.endswith("\n")):
        raise ValueError(f"{ruta.name}: saltos de línea no válidos")
    lineas = texto.split("\n")[:-1]
    if not lineas or tuple(lineas[0].split("\t")) != cabecera:
        raise ValueError(f"{ruta.name}: cabecera distinta de la esperada")
    filas = []
    for n, linea in enumerate(lineas[1:], start=2):
        campos = tuple(linea.split("\t"))
        if len(campos) != len(cabecera):
            raise ValueError(f"{ruta.name}:{n}: número de columnas incorrecto")
        filas.append(campos)
    return filas


def leer_meta(directorio):
    ruta = Path(directorio) / NOMBRE_META
    try:
        meta = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{NOMBRE_META} ilegible") from e
    if not isinstance(meta, dict) or set(meta) != {"version_rxnorm", "fecha", "huella_hex", "sha256"}:
        raise ValueError(f"{NOMBRE_META}: claves distintas de las esperadas")
    if not isinstance(meta["sha256"], dict) or set(meta["sha256"]) != set(_nombres_ficheros()):
        raise ValueError(f"{NOMBRE_META}: la lista de ficheros no es la esperada")
    if meta["huella_hex"] != config.RXNORM_HUELLA_HEX:
        raise ValueError(f"{NOMBRE_META}: huella_hex distinto del de la configuración")
    return meta


def leer(directorio):
    """
    Lee y valida el diccionario. Devuelve (equivalencias, unidades, meta):
    equivalencias es {(huella, campo): (rxcui_pa, metodo)} y unidades es
    {rxcui_pa: unidad}.
    """
    base = Path(directorio)
    meta = leer_meta(base)
    equivalencias = {}
    for h in HEX:
        ruta = base / f"equivalencias_{h}.tsv"
        previa = None
        for fila in _leer_tsv(ruta, CABECERA_EQUIVALENCIAS):
            _validar_fila(*fila)
            if fila[0][0] != h:
                raise ValueError(f"{ruta.name}: la huella {fila[0]} no es de este fichero")
            if previa is not None and (fila[0], fila[1]) <= previa:
                raise ValueError(f"{ruta.name}: filas desordenadas o repetidas")
            previa = (fila[0], fila[1])
            equivalencias[previa] = (fila[2], fila[3])
    unidades = {}
    for rxcui_pa, unidad in _leer_tsv(base / NOMBRE_UNIDADES, CABECERA_UNIDADES):
        _validar_unidad(rxcui_pa, unidad)
        if rxcui_pa in unidades:
            raise ValueError(f"unidades.tsv: {rxcui_pa} repetido")
        unidades[rxcui_pa] = unidad
    return equivalencias, unidades, meta


def verificar(directorio):
    """Comprueba la integridad: sha256 de cada fichero contra meta.json y su contenido."""
    base = Path(directorio)
    meta = leer_meta(base)
    for nombre, esperado in meta["sha256"].items():
        ruta = base / nombre
        if not ruta.is_file():
            raise ValueError(f"Falta {nombre}")
        if _sha256_bytes(ruta.read_bytes()) != esperado:
            raise ValueError(f"{nombre}: la suma sha256 no coincide con meta.json")
    leer(base)
    return meta
