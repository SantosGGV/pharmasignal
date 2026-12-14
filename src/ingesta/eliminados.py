"""
eliminados.py

Lectura de las listas de casos eliminados de FAERS (tarea 1.0). Cada trimestre
trae en data/raw/faers_ascii_<aaaa>q<n>/{Deleted,DELETED}/ un fichero con un
caseid por línea, sin cabecera: son los casos que la FDA ha retirado (duplicados
o retirados por el notificador o por el titular).

Solo usa la biblioteca estándar, para que la ingesta (Spark), los controles
(sin Spark) y las pruebas lean las listas con las mismas reglas.

Reglas (dictamen previo de la 1.0, D4):
- La carpeta se llama Deleted o DELETED y el fichero tiene uno de tres formatos de
  nombre: DELETE<AA>Q<n>.txt, <AA>Q<n>DeletedCases.txt o ADR<AA>Q<n>DeletedCases.txt.
  Se resuelve por patrón, sin distinguir mayúsculas. Tiene que haber exactamente un
  fichero por trimestre; si no, falla.
- Por línea se recortan espacio, tabulador y «\\r»; las que quedan vacías se
  descartan y se cuentan.
- El id se compara por cadena, sin cerrar a entero y sin rellenar con ceros. Si no
  es solo de cifras o tiene más de config.INGESTA_ELIMINADOS_MAX_CIFRAS, no se
  descarta en silencio: se guarda con caseid nulo y valido falso.

Una lista de eliminados es una orden de la FDA de retirar casos: no dice nada de
causalidad ni de ninguna señal.
"""

import re
import sys
from pathlib import Path

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config

PATRON_CARPETA = "faers_ascii_*"
RE_TRIMESTRE = re.compile(r"^faers_ascii_(\d{4}q[1-4])$")
# Formatos de nombre del fichero (insensibles a mayúsculas): etiqueta y patrón.
FORMATOS = (
    ("delete", re.compile(r"DELETE\d{2}Q[1-4]\.txt", re.IGNORECASE)),
    ("deletedcases", re.compile(r"\d{2}Q[1-4]DeletedCases\.txt", re.IGNORECASE)),
    ("adr_deletedcases", re.compile(r"ADR\d{2}Q[1-4]DeletedCases\.txt", re.IGNORECASE)),
)
CARACTERES_RECORTE = " \t\r"
COLUMNAS = ("caseid", "id_original", "trimestre_lista", "fichero", "linea", "formato", "valido")


class ErrorEliminados(Exception):
    """Una carpeta de raw sin exactamente un fichero de eliminados con formato conocido."""


def formato_de(nombre):
    """Etiqueta del formato de nombre de un fichero de eliminados, o None si no es de ninguno."""
    for etiqueta, patron in FORMATOS:
        if patron.fullmatch(nombre):
            return etiqueta
    return None


def ficheros_de_carpeta(carpeta):
    """Los .txt de las carpetas Deleted o DELETED de una carpeta de trimestre.

    Los ficheros que no son .txt (un PDF, por ejemplo) no cuentan.
    """
    return [f for d in sorted(Path(carpeta).iterdir()) if d.is_dir() and d.name.lower() == "deleted"
            for f in sorted(d.iterdir()) if f.is_file() and f.suffix.lower() == ".txt"]


def ficheros_por_trimestre(raw):
    """{trimestre: [fichero]} de las carpetas Deleted o DELETED de cada trimestre de raw.

    Una carpeta faers_ascii_* sin forma de trimestre no se lee (la ingesta tampoco la
    trataría).
    """
    por_trimestre = {}
    for carpeta in sorted(Path(raw).glob(PATRON_CARPETA)):
        m = RE_TRIMESTRE.match(carpeta.name)
        if carpeta.is_dir() and m:
            por_trimestre[m.group(1)] = ficheros_de_carpeta(carpeta)
    return por_trimestre


def fichero_unico(trimestre, ficheros):
    """El único fichero de eliminados del trimestre; falla si no hay uno solo con formato conocido."""
    if len(ficheros) != 1:
        raise ErrorEliminados(f"{trimestre}: se espera un fichero de eliminados y hay {len(ficheros)}: "
                              f"{[f.name for f in ficheros]}")
    if formato_de(ficheros[0].name) is None:
        raise ErrorEliminados(f"{trimestre}: «{ficheros[0].name}» no tiene un formato de nombre conocido")
    return ficheros[0]


def normalizar_id(texto, max_cifras=None):
    """(caseid, valido) de un id ya recortado: solo cifras y de 1 a max_cifras; si no, (None, False)."""
    max_cifras = config.INGESTA_ELIMINADOS_MAX_CIFRAS if max_cifras is None else max_cifras
    if re.fullmatch(r"[0-9]{1,%d}" % max_cifras, texto):
        return texto, True
    return None, False


def leer_fichero(ruta, trimestre, raw, max_cifras=None):
    """Filas de un fichero de eliminados y número de líneas vacías descartadas.

    Cada fila es un diccionario con COLUMNAS. «fichero» va relativo a raw, nunca absoluto.
    Se parte por «\\n» (LF y CRLF valen) y lo que queda tras el último fin de línea no
    es una línea. Un byte que no es UTF-8 válido se sustituye y deja un id no válido.
    """
    etiqueta = formato_de(Path(ruta).name)
    relativo = Path(ruta).relative_to(raw).as_posix()
    lineas = Path(ruta).read_bytes().decode("utf-8", errors="replace").split("\n")
    if lineas[-1] == "":
        lineas.pop()
    filas, descartadas = [], 0
    for n, linea in enumerate(lineas, start=1):
        id_ = linea.strip(CARACTERES_RECORTE)
        if id_ == "":
            descartadas += 1
            continue
        caseid, valido = normalizar_id(id_, max_cifras)
        filas.append({"caseid": caseid, "id_original": linea.removesuffix("\r"), "trimestre_lista": trimestre,
                      "fichero": relativo, "linea": n, "formato": etiqueta, "valido": valido})
    return filas, descartadas


def leer_eliminados(raw, max_cifras=None):
    """(filas, descartadas, trimestres) de todas las listas de eliminados de raw.

    Falla con ErrorEliminados si algún trimestre no tiene exactamente un fichero con
    formato conocido, o si raw no tiene ningún trimestre.
    """
    por_trimestre = ficheros_por_trimestre(raw)
    if not por_trimestre:
        raise ErrorEliminados(f"no hay carpetas {PATRON_CARPETA} en {Path(raw).name}")
    filas, descartadas = [], 0
    for trimestre in sorted(por_trimestre):
        f, d = leer_fichero(fichero_unico(trimestre, por_trimestre[trimestre]), trimestre, raw, max_cifras)
        filas += f
        descartadas += d
    return filas, descartadas, sorted(por_trimestre)
