"""
controles_trimestre.py

Controles de calidad por trimestre (0.6). Esta primera parte vigila raw: que
estén todas las carpetas de trimestre y todas las tablas, que la cabecera de
cada fichero sea la de la especificación de la FDA, cuántas filas trae cada
fichero según una definición de línea fijada de antemano y que las sumas
sha256 registradas coincidan en los dos sentidos.

Solo usa la biblioteca estándar: no hay Spark, ni pandas, ni escritura alguna.
Las funciones son puras y reciben la raíz de raw, la ruta de las sumas y las
cabeceras esperadas como argumentos, para poder probarlas con datos sintéticos.
Los umbrales y las rutas reales llegan por config.toml cuando se compongan los
controles completos (el main y la línea de órdenes llegan en un paso posterior).

Estos controles miden si lo que entra cambia de forma, de integridad o de
codificación. No miden señales: una señal es una hipótesis de trabajo, no una
prueba de causalidad, y un cambio en el número de notificaciones no es un cambio
en la incidencia.

Definiciones fijadas en el dictamen previo de la 0.6 (docs/ciencia/):
- C2a. Una línea termina en «\\n», «\\r\\n» o un «\\r» suelto, como en el lector de
  líneas de Hadoop. Se lee en binario y la última línea sin terminador cuenta.
  Una línea en blanco es la que solo tiene bytes menores o iguales que 0x20, que
  Spark descarta. Filas esperadas = líneas físicas - líneas en blanco - 1.
- C2g. Los trimestres se comparan como la tupla (año, n), nunca como texto.
- C3. La cabecera se compara exacta, sin su terminador y sin quitar el BOM.
- C4. Integridad en los dos sentidos y sin huecos entre trimestres.
"""

import fnmatch
import hashlib
import os
import re
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

# Límites técnicos de la lectura (no son umbrales de los controles): el tamaño de
# cada trozo y los bytes máximos que se leen buscando el fin de la primera línea.
TAM_TROZO = 8 * 1024 * 1024
TOPE_CABECERA = 65536

# Carpetas de raw: la que casa con el glob de la ingesta y la que es válida.
PATRON_CARPETA = "faers_ascii_*"
RE_CARPETA_TRIMESTRE = re.compile(r"^faers_ascii_(\d{4})q([1-4])$")
RE_SUMA = re.compile(r"^([0-9a-fA-F]{64})  (.+)$")

SENTIDOS = ("sube", "cae", "ninguno")
SEVERIDADES = ("fallo", "aviso")
ESTADOS = ("abierto", "aceptado")

# Bytes que no cuentan como contenido de una línea (menores o iguales que 0x20).
_ESPACIOS = bytes(range(0x21))
# Línea en blanco dentro de un trozo que empieza en un inicio de línea: solo bytes
# <= 0x20 y distintos de los terminadores, y después su terminador. Un «\r» seguido
# de «\n» es un único terminador, no el inicio de una línea nueva.
_RE_EN_BLANCO = re.compile(
    rb"(?:\A|(?<=\n)|(?<=\r)(?!\n))[\x00-\x09\x0b\x0c\x0e-\x20]*(?:\r\n|\r|\n)")


@dataclass
class Hallazgo:
    """Un resultado de un control que no pasa (o que pasa con aviso).

    valor es lo observado y referencia lo esperado o la línea base; umbral es el
    límite que se ha cruzado, si el control tiene uno.
    """
    control: str
    severidad: str
    tabla: str = ""
    columna: str = ""
    codigo: str = ""
    trimestre: str = ""
    sentido: str = "ninguno"
    valor: object = None
    referencia: object = None
    umbral: object = None
    estado: str = "abierto"

    def __post_init__(self):
        if self.severidad not in SEVERIDADES:
            raise ValueError(f"severidad no válida: {self.severidad!r}")
        if self.sentido not in SENTIDOS:
            raise ValueError(f"sentido no válido: {self.sentido!r}")
        if self.estado not in ESTADOS:
            raise ValueError(f"estado no válido: {self.estado!r}")

    @property
    def clave_trimestre(self):
        """Tupla (año, n) del trimestre del hallazgo; (0, 0) si no tiene."""
        return clave_trimestre(self.trimestre) if self.trimestre else (0, 0)

    def a_dict(self):
        return asdict(self)


def clave_trimestre(trimestre):
    """De «2025q3» a (2025, 3). Los trimestres se ordenan y comparan así, no como texto."""
    m = re.fullmatch(r"(\d{4})q([1-4])", trimestre)
    if not m:
        raise ValueError(f"trimestre no válido: {trimestre!r}")
    return int(m.group(1)), int(m.group(2))


def _texto_trimestre(clave):
    return f"{clave[0]}q{clave[1]}"


def _ordinal(clave):
    return clave[0] * 4 + clave[1] - 1


def _trimestre_de_ruta(ruta_relativa):
    """Trimestre de una ruta relativa a raw (faers_ascii_2025q4/...), o «» si no lo tiene."""
    m = RE_CARPETA_TRIMESTRE.match(PurePosixPath(ruta_relativa).parts[0])
    return f"{m.group(1)}q{m.group(2)}" if m else ""


def _visible(texto):
    """Texto con los caracteres de control y no ASCII escapados (un BOM se ve como \\ufeff)."""
    return texto.encode("unicode_escape").decode("ascii")


# --- Carpetas de raw (C4) -----------------------------------------------------

def listar_trimestres(raiz):
    """Recorre las carpetas de raw (no un glob) y las clasifica.

    Devuelve (trimestres, hallazgos). trimestres es la lista ordenada por (año, n)
    de (trimestre, ruta). Una carpeta que casa con faers_ascii_* pero no con
    faers_ascii_<aaaa>q<1-4> es un fallo, porque la ingesta la leería; cualquier
    otra carpeta es un aviso. Un hueco entre el primer y el último trimestre es un
    fallo. Los ficheros sueltos de la raíz de raw se ignoran.
    """
    trimestres, hallazgos = [], []
    with os.scandir(raiz) as it:
        entradas = sorted((e for e in it if e.is_dir()), key=lambda e: e.name)
    for e in entradas:
        m = RE_CARPETA_TRIMESTRE.match(e.name)
        if m:
            trimestres.append((f"{m.group(1)}q{m.group(2)}", e.path))
        elif fnmatch.fnmatchcase(e.name, PATRON_CARPETA):
            hallazgos.append(Hallazgo("carpeta_mal_formada", "fallo", codigo=e.name,
                                      referencia="faers_ascii_<aaaa>q<1-4>"))
        else:
            hallazgos.append(Hallazgo("carpeta_desconocida", "aviso", codigo=e.name))
    trimestres.sort(key=lambda t: clave_trimestre(t[0]))
    if trimestres:
        presentes = {_ordinal(clave_trimestre(t)) for t, _ in trimestres}
        primero = _ordinal(clave_trimestre(trimestres[0][0]))
        ultimo = _ordinal(clave_trimestre(trimestres[-1][0]))
        for o in range(primero, ultimo + 1):
            if o not in presentes:
                clave = (o // 4, o % 4 + 1)
                hallazgos.append(Hallazgo("trimestre_falta", "fallo", trimestre=_texto_trimestre(clave)))
    return trimestres, hallazgos


def localizar_ficheros(trimestres, tablas):
    """Busca en cada trimestre los ficheros de cada tabla, igual que la ingesta.

    Dentro de <trimestre>/ASCII/ (nombre exacto, con esa caja) busca {TABLA}*.txt.
    Con 0 ficheros da un fallo tabla_falta y con más de 1, tabla_repetida: así,
    «ascii/» o «demo25q4.txt» dan tabla_falta. Devuelve (ficheros, hallazgos);
    ficheros es una lista de (trimestre, tabla, ruta).
    """
    ficheros, hallazgos = [], []
    for trimestre, carpeta in trimestres:
        ascii_dir = os.path.join(carpeta, "ASCII")
        nombres = []
        if os.path.isdir(ascii_dir):
            with os.scandir(ascii_dir) as it:
                nombres = sorted(e.name for e in it if e.is_file())
        for tabla in tablas:
            patron = f"{tabla.upper()}*.txt"
            casan = [n for n in nombres if fnmatch.fnmatchcase(n, patron)]
            if not casan:
                hallazgos.append(Hallazgo("tabla_falta", "fallo", tabla=tabla, trimestre=trimestre,
                                          referencia=f"ASCII/{patron}"))
            elif len(casan) > 1:
                hallazgos.append(Hallazgo("tabla_repetida", "fallo", tabla=tabla, trimestre=trimestre,
                                          valor=casan, referencia=f"ASCII/{patron}"))
            for n in casan:
                ficheros.append((trimestre, tabla, os.path.join(ascii_dir, n)))
    return ficheros, hallazgos


# --- Una pasada por fichero: sha256, líneas (C2a) y primera línea ---------------

def _contar_completas(trozo):
    """Cuenta (líneas, en blanco, «\\r» sueltos) de un trozo que empieza en un inicio de
    línea y termina en un terminador completo."""
    cr = trozo.count(b"\r")
    crlf = trozo.count(b"\r\n")
    sueltos = cr - crlf
    lineas = trozo.count(b"\n") + sueltos
    blancas = len(_RE_EN_BLANCO.findall(trozo))
    return lineas, blancas, sueltos


def _ultimo_terminador(datos):
    return max(datos.rfind(b"\n"), datos.rfind(b"\r"))


def escanear_fichero(ruta, tam_trozo=TAM_TROZO, tope_cabecera=TOPE_CABECERA):
    """Una sola pasada, por trozos: sha256, líneas según C2a y primera línea.

    Devuelve un diccionario con sha256, lineas_fisicas, lineas_blanco, cr_sueltos,
    filas_esperadas (físicas - en blanco - 1, y nunca menos de 0), la cabecera
    (bytes, sin su terminador y sin quitar el BOM) y cabecera_excedida, que es True
    si no apareció un terminador en los primeros tope_cabecera bytes.

    Un «\\r\\n» partido entre dos trozos se cuenta como un solo terminador, porque
    un «\\r» al final de un trozo se guarda para decidirlo con el siguiente.
    """
    sha = hashlib.sha256()
    fisicas = blancas = sueltos = 0
    resto = b""
    buf_cab = b""
    cab_lista = False
    cabecera, excedida = b"", False
    with open(ruta, "rb") as f:
        while True:
            trozo = f.read(tam_trozo)
            if not trozo:
                break
            sha.update(trozo)
            if not cab_lista:
                buf_cab += trozo
                pos = min((p for p in (buf_cab.find(b"\n"), buf_cab.find(b"\r")) if p >= 0), default=-1)
                if pos >= 0 and pos <= tope_cabecera:
                    cabecera, cab_lista = buf_cab[:pos], True
                elif len(buf_cab) > tope_cabecera:
                    cabecera, excedida, cab_lista = buf_cab[:tope_cabecera], True, True
                if cab_lista:
                    buf_cab = b""
            datos = resto + trozo
            fin = len(datos) - 1 if datos.endswith(b"\r") else len(datos)
            idx = _ultimo_terminador(datos[:fin])
            if idx < 0:
                resto = datos
                continue
            completas, resto = datos[:idx + 1], datos[idx + 1:]
            l, b, s = _contar_completas(completas)
            fisicas, blancas, sueltos = fisicas + l, blancas + b, sueltos + s
    if not cab_lista:
        # Fichero de una sola línea (o vacío), sin terminador en todo su contenido.
        if len(buf_cab) > tope_cabecera:
            cabecera, excedida = buf_cab[:tope_cabecera], True
        else:
            cabecera = buf_cab
    if resto:
        idx = _ultimo_terminador(resto)
        if idx >= 0:
            l, b, s = _contar_completas(resto[:idx + 1])
            fisicas, blancas, sueltos = fisicas + l, blancas + b, sueltos + s
        ultima = resto[idx + 1:]
        if ultima:
            fisicas += 1
            if not ultima.strip(_ESPACIOS):
                blancas += 1
    return {
        "sha256": sha.hexdigest(),
        "lineas_fisicas": fisicas,
        "lineas_blanco": blancas,
        "cr_sueltos": sueltos,
        "filas_esperadas": max(fisicas - blancas - 1, 0),
        "cabecera": cabecera,
        "cabecera_excedida": excedida,
    }


def sha256_fichero(ruta, tam_trozo=TAM_TROZO):
    """sha256 de un fichero leído por trozos."""
    sha = hashlib.sha256()
    with open(ruta, "rb") as f:
        while True:
            trozo = f.read(tam_trozo)
            if not trozo:
                break
            sha.update(trozo)
    return sha.hexdigest()


# --- Cabecera (C3) ----------------------------------------------------------------

def controlar_cabecera(tabla, trimestre, cabecera, excedida, esperada):
    """Compara la primera línea con la esperada, exacta: un BOM, una mayúscula, un
    espacio o un «$» final son diferencia. Devuelve una lista con 0 o 1 hallazgos."""
    esperada_b = esperada.encode("utf-8")
    if not excedida and cabecera == esperada_b:
        return []
    if excedida:
        valor = f"sin terminador en los primeros {len(cabecera)} bytes"
    else:
        valor = _visible(cabecera.decode("utf-8", "backslashreplace"))
    return [Hallazgo("cabecera", "fallo", tabla=tabla, trimestre=trimestre,
                     valor=valor, referencia=esperada)]


# --- Sumas (C4 y R10) -------------------------------------------------------------

def leer_sumas(ruta_sumas):
    """Lee el fichero de sumas: «<64 hexadecimales>  <ruta relativa a raw>» por línea.

    Una línea mal formada es un fallo suma_mal_formada: otro formato, una ruta
    absoluta o con «..», o una línea vacía. Una ruta repetida es suma_repetida.
    Devuelve (entradas, hallazgos); entradas es un diccionario ruta -> sha256 en
    minúsculas.
    """
    entradas, hallazgos = {}, []
    with open(ruta_sumas, "r", encoding="utf-8", errors="replace", newline="") as f:
        texto = f.read()
    for n, linea in enumerate(texto.splitlines(), start=1):
        m = RE_SUMA.match(linea)
        ruta = m.group(2) if m else ""
        partes = PurePosixPath(ruta).parts
        if (not m or ruta.startswith("/") or ".." in partes or "\\" in ruta
                or ruta != ruta.strip() or ruta in (".", "")):
            hallazgos.append(Hallazgo("suma_mal_formada", "fallo", codigo=f"línea {n}",
                                      valor=_visible(linea[:120])))
            continue
        if ruta in entradas:
            hallazgos.append(Hallazgo("suma_repetida", "fallo", codigo=ruta,
                                      trimestre=_trimestre_de_ruta(ruta)))
            continue
        entradas[ruta] = m.group(1).lower()
    return entradas, hallazgos


def _ficheros_txt(raiz):
    """Rutas relativas (con «/») de todos los .txt bajo raw: ASCII, Deleted y DELETED."""
    rutas = []
    for dirpath, _dirs, nombres in os.walk(raiz):
        for n in nombres:
            if n.lower().endswith(".txt"):
                rel = os.path.relpath(os.path.join(dirpath, n), raiz)
                rutas.append(rel.replace(os.sep, "/"))
    return sorted(rutas)


def verificar_sumas(raiz, ruta_sumas, shas_conocidos=None, tam_trozo=TAM_TROZO):
    """Integridad de raw en los dos sentidos.

    - suma_sin_fichero: una entrada de la lista sin su fichero (PDF incluidos).
    - suma_distinta: el fichero existe y su sha256 no coincide.
    - fichero_sin_suma: un .txt de raw (ASCII, Deleted o DELETED) sin entrada.
    shas_conocidos son los sha256 ya calculados en la pasada por fichero (ruta
    relativa -> sha256), para no leer dos veces los .txt de ASCII. Devuelve
    (hallazgos, resumen); resumen cuenta las entradas y las comprobadas.
    """
    shas_conocidos = shas_conocidos or {}
    entradas, hallazgos = leer_sumas(ruta_sumas)
    comprobadas = 0
    for rel, esperada in sorted(entradas.items()):
        ruta = os.path.join(raiz, *PurePosixPath(rel).parts)
        trimestre = _trimestre_de_ruta(rel)
        if not os.path.isfile(ruta):
            hallazgos.append(Hallazgo("suma_sin_fichero", "fallo", codigo=rel, trimestre=trimestre))
            continue
        real = shas_conocidos.get(rel) or sha256_fichero(ruta, tam_trozo)
        comprobadas += 1
        if real != esperada:
            hallazgos.append(Hallazgo("suma_distinta", "fallo", codigo=rel, trimestre=trimestre,
                                      valor=real, referencia=esperada))
    for rel in _ficheros_txt(raiz):
        if rel not in entradas:
            hallazgos.append(Hallazgo("fichero_sin_suma", "fallo", codigo=rel,
                                      trimestre=_trimestre_de_ruta(rel)))
    return hallazgos, {"entradas": len(entradas), "comprobadas": comprobadas}


# --- Composición de los controles de raw ------------------------------------------

def controlar_raw(raiz, ruta_sumas, cabeceras, tam_trozo=TAM_TROZO, tope_cabecera=TOPE_CABECERA):
    """Todos los controles de raw. cabeceras es el diccionario tabla -> cabecera esperada.

    Devuelve un diccionario con los hallazgos (instancias de Hallazgo, ordenadas por
    trimestre como tupla), los ficheros escaneados (tabla, trimestre, ruta relativa,
    sha256 y líneas) y el resumen de las sumas. Solo lee raw: no escribe nada.
    """
    trimestres, hallazgos = listar_trimestres(raiz)
    ficheros, h_tablas = localizar_ficheros(trimestres, list(cabeceras))
    hallazgos += h_tablas
    escaneados, shas = [], {}
    for trimestre, tabla, ruta in ficheros:
        r = escanear_fichero(ruta, tam_trozo, tope_cabecera)
        rel = os.path.relpath(ruta, raiz).replace(os.sep, "/")
        shas[rel] = r["sha256"]
        hallazgos += controlar_cabecera(tabla, trimestre, r["cabecera"], r["cabecera_excedida"],
                                        cabeceras[tabla])
        escaneados.append({
            "tabla": tabla, "trimestre": trimestre, "ruta": rel, "sha256": r["sha256"],
            "lineas_fisicas": r["lineas_fisicas"], "lineas_blanco": r["lineas_blanco"],
            "cr_sueltos": r["cr_sueltos"], "filas_esperadas": r["filas_esperadas"],
        })
    h_sumas, resumen_sumas = verificar_sumas(raiz, ruta_sumas, shas, tam_trozo)
    hallazgos += h_sumas
    hallazgos.sort(key=lambda h: (h.clave_trimestre, h.control, h.tabla, h.codigo))
    return {
        "trimestres": [t for t, _ in trimestres],
        "hallazgos": hallazgos,
        "ficheros": escaneados,
        "sumas": resumen_sumas,
    }
