"""
config.py

Carga config.toml y expone sus valores como constantes con el prefijo de su
sección: [senal] prr_min -> SENAL_PRR_MIN. Solo usa la biblioteca estándar,
para que funcione igual en el pipeline, en la interfaz, en Docker y en el CI.

La base del proyecto es la raíz del repositorio. Si se define la variable de
entorno PHARMASIGNAL_BASE, se usa esa en su lugar.
"""

import os
import tomllib
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[1]

with open(RAIZ_REPO / "config.toml", "rb") as f:
    _cfg = tomllib.load(f)

BASE = Path(os.environ.get("PHARMASIGNAL_BASE", RAIZ_REPO)).expanduser()

# Rutas absolutas, como texto, porque los scripts las componen con f-strings.
RUTAS_RAW = str(BASE / _cfg["rutas"]["raw"])
RUTAS_BRONCE = str(BASE / _cfg["rutas"]["bronce"])
RUTAS_PLATA = str(BASE / _cfg["rutas"]["plata"])
RUTAS_ORO = str(BASE / _cfg["rutas"]["oro"])
RUTAS_DICCIONARIOS = str(BASE / _cfg["rutas"]["diccionarios"])
RUTAS_OUTPUTS = str(BASE / _cfg["rutas"]["outputs"])
RUTAS_LOGS = str(BASE / _cfg["rutas"]["logs"])
RUTAS_EJECUCIONES = str(BASE / _cfg["rutas"]["ejecuciones"])
RUTAS_COMPARACIONES = str(BASE / _cfg["rutas"]["comparaciones"])
RUTAS_CONTROLES = str(BASE / _cfg["rutas"]["controles"])


def _validar_revision(ruta):
    """[rutas] revision (1.7) lleva datos de casos: relativa a la base y dentro de
    data/_base_*/, que es lo que Git ignora."""
    if not isinstance(ruta, str):
        raise TypeError("config.toml: «revision» de [rutas] tiene que ser un texto")
    partes = Path(ruta).parts
    if (Path(ruta).is_absolute() or ".." in partes or len(partes) < 2
            or partes[0] != "data" or not partes[1].startswith("_base_")):
        raise ValueError("config.toml: «revision» de [rutas] tiene que ser relativa y estar en data/_base_*/")


_validar_revision(_cfg["rutas"]["revision"])
RUTAS_REVISION = str(BASE / _cfg["rutas"]["revision"])

SENAL_PRR_MIN = _cfg["senal"]["prr_min"]
SENAL_CASOS_MIN = _cfg["senal"]["casos_min"]
SENAL_CHI2_MIN = _cfg["senal"]["chi2_min"]
SENAL_ROR_IC_INF_UMBRAL = _cfg["senal"]["ror_ic_inf_umbral"]
SENAL_IC025_UMBRAL = _cfg["senal"]["ic025_umbral"]

INGESTA_ELIMINADOS_MAX_CIFRAS = _cfg["ingesta"]["eliminados_max_cifras"]
CURACION_HORAS_POR_ANIO = _cfg["curacion"]["horas_por_anio"]

INTERFAZ_MIN_CASOS_RESPALDO = _cfg["interfaz"]["min_casos_respaldo"]

PROYECTO_URL_CODIGO = _cfg["proyecto"]["url_codigo"]
PROYECTO_URL_LICENCIA = _cfg["proyecto"]["url_licencia"]

LISTADOS_TRIVIAL_MIN_C = _cfg["listados"]["trivial_min_c"]
LISTADOS_TRIVIAL_MIN_REPORTES_FARMACO = _cfg["listados"]["trivial_min_reportes_farmaco"]

GEOGRAFIA_MIN_CASOS_ES = _cfg["geografia"]["min_casos_es"]
GEOGRAFIA_MIN_CASOS_GLOBAL = _cfg["geografia"]["min_casos_global"]
GEOGRAFIA_MIN_CASOS_DIVERGENCIA = _cfg["geografia"]["min_casos_divergencia"]
GEOGRAFIA_MIN_GLOBAL_DIVERGENCIA = _cfg["geografia"]["min_global_divergencia"]
GEOGRAFIA_MIN_REPORTES_PAIS = _cfg["geografia"]["min_reportes_pais"]
GEOGRAFIA_ULTIMO_TRIMESTRE_ES = _cfg["geografia"]["ultimo_trimestre_es"]
GEOGRAFIA_TRIMESTRES_RECODIFICADOS = _cfg["geografia"]["trimestres_recodificados"]

EXPLORADOR_MIN_REPORTES_FARMACO = _cfg["explorador"]["min_reportes_farmaco"]
EXPLORADOR_MIN_CASOS_REACCION = _cfg["explorador"]["min_casos_reaccion"]
EXPLORADOR_MIN_REPORTES_PAIS = _cfg["explorador"]["min_reportes_pais"]

COMPARADOR_RTOL = _cfg["comparador"]["rtol"]
COMPARADOR_FILAS_LOTE = _cfg["comparador"]["filas_lote"]
COMPARADOR_CRUZAR_MAX_FILAS = _cfg["comparador"]["cruzar_max_filas"]

CIENCIA_MEMORIA_GB = _cfg["ciencia"]["memoria_gb"]
CIENCIA_FILAS_LOTE = _cfg["ciencia"]["filas_lote"]
CIENCIA_GRUPOS_MAX = _cfg["ciencia"]["grupos_max"]
CIENCIA_LIMITE_FILAS = _cfg["ciencia"]["limite_filas"]


AUTONOMIA_CI_ESPERA_MIN = _cfg["autonomia"]["ci_espera_min"]
AUTONOMIA_FICHEROS_PROTEGIDOS = list(_cfg["autonomia"]["ficheros_protegidos"])
AUTONOMIA_FICHEROS_MAQUINARIA = list(_cfg["autonomia"]["ficheros_maquinaria"])
AUTONOMIA_DOMINIOS = list(_cfg["autonomia"]["dominios"])
AUTONOMIA_DOMINIOS_CONSULTA = list(_cfg["autonomia"]["dominios_consulta"])
AUTONOMIA_RETROCESOS_MIN = list(_cfg["autonomia"]["retrocesos_min"])
AUTONOMIA_SESIONES_DIA_MAX = _cfg["autonomia"]["sesiones_dia_max"]
AUTONOMIA_SESION_MAX_H = _cfg["autonomia"]["sesion_max_h"]
AUTONOMIA_RETENCION_DIAS = _cfg["autonomia"]["retencion_dias"]

LANZADOR_CANDADO = str(Path(_cfg["lanzador"]["candado"]).expanduser())
LANZADOR_ESPACIO_MIN_GB = _cfg["lanzador"]["espacio_min_gb"]
LANZADOR_ESPERA_TERMINAR_S = _cfg["lanzador"]["espera_terminar_s"]
LANZADOR_DISCOS_EXTRA = _cfg["lanzador"]["discos_extra"]
LANZADOR_TEMPORAL = str(Path(_cfg["lanzador"]["temporal"]).expanduser())
LANZADOR_IVY = str(Path(_cfg["lanzador"]["ivy"]).expanduser())


def entorno_spark():
    """Variables de entorno para que Spark escriba su temporal en LANZADOR_TEMPORAL
    y no en /tmp, que el sandbox deja en solo lectura.

    La JVM no mira TMPDIR, y spark-submit crea su carpeta temporal antes de leer la
    configuración de la sesión: por eso va por SPARK_SUBMIT_OPTS (java.io.tmpdir, e
    ivy.home para la caché de paquetes) y SPARK_LOCAL_DIRS (spark.local.dir). Crea
    las carpetas, solo para el usuario.
    """
    temporal, ivy = Path(LANZADOR_TEMPORAL), Path(LANZADOR_IVY)
    for carpeta in (temporal, ivy):
        carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
    previas = os.environ.get("SPARK_SUBMIT_OPTS", "").split()
    nuevas = [o for o in (f"-Djava.io.tmpdir={temporal}", f"-Divy.home={ivy}") if o not in previas]
    opts = " ".join(previas + nuevas)
    return {"TMPDIR": str(temporal), "SPARK_LOCAL_DIRS": str(temporal), "SPARK_SUBMIT_OPTS": opts}


def _ruta(clave):
    """Ruta absoluta de una clave de [rutas]; falla con un mensaje claro si no existe."""
    if clave not in _cfg["rutas"]:
        raise KeyError(f"config.toml: la clave «{clave}» no está en [rutas]")
    return str(BASE / _cfg["rutas"][clave])


# Fases del lanzador con los scripts y las rutas ya resueltos a absolutos.
LANZADOR_FASES = [
    {
        "nombre": f["nombre"],
        "scripts": [str(RAIZ_REPO / s) for s in f["scripts"]],
        "entrada": [_ruta(c) for c in f["entrada"]],
        "salida": [_ruta(c) for c in f["salida"]],
        "escribe_tablas": f["escribe_tablas"],
    }
    for f in _cfg["lanzador"]["fases"]
]
LANZADOR_FUERA = [
    {"script": str(RAIZ_REPO / f["script"]), "motivo": f["motivo"]}
    for f in _cfg["lanzador"].get("fuera", [])
]


def _validar_referencia(sec):
    """Comprueba los tipos de [referencia]; falla con un mensaje claro si no encajan."""
    esperados = {"muestra": str, "memoria_min_gb": (int, float), "rtol": float}
    for clave, tipo in esperados.items():
        if clave not in sec:
            raise KeyError(f"config.toml: falta «{clave}» en [referencia]")
        if isinstance(sec[clave], bool) or not isinstance(sec[clave], tipo):
            raise TypeError(f"config.toml: «{clave}» de [referencia] tiene un tipo no válido")
    for f in sec.get("fuera", []):
        if not isinstance(f.get("script"), str) or not isinstance(f.get("motivo"), str):
            raise TypeError("config.toml: cada [[referencia.fuera]] necesita «script» y «motivo» de texto")


_validar_referencia(_cfg["referencia"])

# Prueba de referencia (0.5). La muestra va resuelta contra la raíz del repo, no
# contra BASE: es parte del código y no se mueve con PHARMASIGNAL_BASE.
REFERENCIA_MUESTRA = str(RAIZ_REPO / _cfg["referencia"]["muestra"])
REFERENCIA_MEMORIA_MIN_GB = _cfg["referencia"]["memoria_min_gb"]
REFERENCIA_RTOL = _cfg["referencia"]["rtol"]
REFERENCIA_FUERA = [
    {"script": str(RAIZ_REPO / f["script"]), "motivo": f["motivo"]}
    for f in _cfg["referencia"].get("fuera", [])
]


# Tablas de la ingesta (ingesta_faers.py): las que tienen que traer sus cabeceras.
_TABLAS_CABECERA = ("demo", "drug", "reac", "outc", "indi", "ther", "rpsr")
_CLASES_ACEPTACION = ("A", "B", "C", "D")
_SENTIDOS_ACEPTACION = ("sube", "cae", "ninguno")


def _es_numero(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _validar_duplicados(sec):
    """Comprueba tipos y rangos de [curacion.duplicados] (1.7), y que la regla
    relajada contenga a la estricta; falla con un mensaje claro si no encajan."""
    donde = "[curacion.duplicados]"
    enteros = (
        "fecha_dif_max_dias", "fecha_dif_max_dias_relajada", "edad_menores_meses",
        "edad_dif_max_meses", "edad_dif_max_meses_menores", "edad_dif_max_meses_relajada",
        "edad_dif_max_meses_menores_relajada", "reacciones_comunes_min_relajada",
        "fallos_max", "fallos_max_relajada", "bloque_max_casos", "muestra_total",
        "muestra_estricta", "muestra_relajada", "muestra_casi", "casi_fecha_dif_min_dias",
        "casi_fecha_dif_max_dias", "casi_farmacos_comunes_min", "casi_reacciones_comunes_min",
        "pais_min_casos_evaluables", "casi_duplicados_alarma",
    )
    proporciones = (
        "jaccard_farmacos_min", "jaccard_reacciones_min", "solape_farmacos_min_relajada",
        "bloque_afectados_max_prop", "orden_inverso_cambio_max", "precision_cota_superior_min",
        "azar_estricta_max", "no_se_sabe_max_prop", "precision_azar_margen",
    )
    textos = ("pais_agregado_ue", "semilla")
    listas = ("paises_nulos", "paises_eee", "edad_cod_nulos", "remitente_signos_and",
              "remitente_palabras", "remitentes_nulos")
    for clave in (*enteros, *proporciones, *textos, *listas, "desplazamientos_dias"):
        if clave not in sec:
            raise KeyError(f"config.toml: falta «{clave}» en {donde}")
    for clave in enteros:
        if isinstance(sec[clave], bool) or not isinstance(sec[clave], int):
            raise TypeError(f"config.toml: «{clave}» de {donde} tiene que ser un entero")
        if sec[clave] < 0:
            raise ValueError(f"config.toml: «{clave}» de {donde} no puede ser negativo")
    # Solo pueden valer 0 las tolerancias y los fallos admitidos de las dos reglas.
    for clave in ("edad_menores_meses", "reacciones_comunes_min_relajada", "bloque_max_casos",
                  "muestra_total", "muestra_estricta", "muestra_relajada", "muestra_casi",
                  "casi_farmacos_comunes_min", "casi_reacciones_comunes_min",
                  "pais_min_casos_evaluables", "casi_duplicados_alarma"):
        if not sec[clave] > 0:
            raise ValueError(f"config.toml: «{clave}» de {donde} tiene que ser mayor que 0")
    for clave in proporciones:
        if not isinstance(sec[clave], float):
            raise TypeError(f"config.toml: «{clave}» de {donde} tiene que ser un decimal")
        if not 0 < sec[clave] <= 1:
            raise ValueError(f"config.toml: «{clave}» de {donde} tiene que estar entre 0 (excluido) y 1")
    for clave in textos:
        if not isinstance(sec[clave], str):
            raise TypeError(f"config.toml: «{clave}» de {donde} tiene que ser un texto")
        if not sec[clave].strip() or "|" in sec[clave]:
            raise ValueError(f"config.toml: «{clave}» de {donde} no puede estar vacío ni llevar «|»")
    for clave in listas:
        valor = sec[clave]
        if not isinstance(valor, list) or not valor or not all(isinstance(v, str) and v for v in valor):
            raise TypeError(f"config.toml: «{clave}» de {donde} tiene que ser una lista de textos no vacía")
        # Se comparan con campos ya en mayúsculas y sin espacios en los extremos.
        if any(v != v.strip().upper() for v in valor):
            raise ValueError(f"config.toml: «{clave}» de {donde} va en mayúsculas y sin espacios sobrantes")
        if len(set(valor)) != len(valor):
            raise ValueError(f"config.toml: «{clave}» de {donde} tiene valores repetidos")
    if not all(len(p) == 2 and p.isalpha() for p in sec["paises_eee"]):
        raise ValueError(f"config.toml: «paises_eee» de {donde} son códigos de dos letras")
    if sec["pais_agregado_ue"] in sec["paises_eee"]:
        raise ValueError(f"config.toml: «pais_agregado_ue» de {donde} no puede estar en «paises_eee»")
    if not all(p.isalnum() for p in sec["remitente_palabras"]):
        raise ValueError(f"config.toml: «remitente_palabras» de {donde} son palabras sueltas, sin puntuación")

    # La relajada contiene a la estricta: ninguna tolerancia suya es más dura.
    for estricta, relajada in (("fecha_dif_max_dias", "fecha_dif_max_dias_relajada"),
                               ("edad_dif_max_meses", "edad_dif_max_meses_relajada"),
                               ("edad_dif_max_meses_menores", "edad_dif_max_meses_menores_relajada"),
                               ("fallos_max", "fallos_max_relajada"),
                               ("solape_farmacos_min_relajada", "jaccard_farmacos_min")):
        if not sec[estricta] <= sec[relajada]:
            raise ValueError(f"config.toml: «{estricta}» no puede superar a «{relajada}» en {donde}")
    # Un Jaccard mayor que 0 solo garantiza una reacción común.
    if sec["reacciones_comunes_min_relajada"] != 1:
        raise ValueError(f"config.toml: «reacciones_comunes_min_relajada» de {donde} tiene que ser 1")
    # Fecha, edad y sexo: tres campos.
    if sec["fallos_max_relajada"] > 3:
        raise ValueError(f"config.toml: «fallos_max_relajada» de {donde} no puede pasar de 3")

    desplazamientos = sec["desplazamientos_dias"]
    if (not isinstance(desplazamientos, list) or not desplazamientos
            or not all(isinstance(d, int) and not isinstance(d, bool) for d in desplazamientos)):
        raise TypeError(f"config.toml: «desplazamientos_dias» de {donde} tiene que ser una lista de enteros")
    # El azar a k días usa d - k y d + k: d tiene que superar la ventana relajada.
    if (len(set(desplazamientos)) != len(desplazamientos)
            or any(d <= sec["fecha_dif_max_dias_relajada"] for d in desplazamientos)):
        raise ValueError(f"config.toml: «desplazamientos_dias» de {donde} no se repiten y superan la ventana relajada")

    if not (sec["fecha_dif_max_dias_relajada"] < sec["casi_fecha_dif_min_dias"]
            <= sec["casi_fecha_dif_max_dias"]):
        raise ValueError(f"config.toml: la ventana de casi-candidatos de {donde} va después de la relajada")
    if sec["muestra_total"] != sec["muestra_estricta"] + sec["muestra_relajada"] + sec["muestra_casi"]:
        raise ValueError(f"config.toml: el reparto de la muestra de {donde} no suma «muestra_total»")


_validar_duplicados(_cfg["curacion"]["duplicados"])

# Duplicados entre remitentes por reglas (1.7), preregistrados en el dictamen previo.
_dup = _cfg["curacion"]["duplicados"]
CURACION_DUPLICADOS_PAISES_NULOS = list(_dup["paises_nulos"])
CURACION_DUPLICADOS_PAIS_AGREGADO_UE = _dup["pais_agregado_ue"]
CURACION_DUPLICADOS_PAISES_EEE = list(_dup["paises_eee"])
CURACION_DUPLICADOS_EDAD_COD_NULOS = list(_dup["edad_cod_nulos"])
CURACION_DUPLICADOS_REMITENTE_SIGNOS_AND = list(_dup["remitente_signos_and"])
CURACION_DUPLICADOS_REMITENTE_PALABRAS = list(_dup["remitente_palabras"])
CURACION_DUPLICADOS_REMITENTES_NULOS = list(_dup["remitentes_nulos"])
CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS = _dup["fecha_dif_max_dias"]
CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA = _dup["fecha_dif_max_dias_relajada"]
CURACION_DUPLICADOS_EDAD_MENORES_MESES = _dup["edad_menores_meses"]
CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES = _dup["edad_dif_max_meses"]
CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_MENORES = _dup["edad_dif_max_meses_menores"]
CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_RELAJADA = _dup["edad_dif_max_meses_relajada"]
CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_MENORES_RELAJADA = _dup["edad_dif_max_meses_menores_relajada"]
CURACION_DUPLICADOS_JACCARD_FARMACOS_MIN = _dup["jaccard_farmacos_min"]
CURACION_DUPLICADOS_JACCARD_REACCIONES_MIN = _dup["jaccard_reacciones_min"]
CURACION_DUPLICADOS_SOLAPE_FARMACOS_MIN_RELAJADA = _dup["solape_farmacos_min_relajada"]
CURACION_DUPLICADOS_REACCIONES_COMUNES_MIN_RELAJADA = _dup["reacciones_comunes_min_relajada"]
CURACION_DUPLICADOS_FALLOS_MAX = _dup["fallos_max"]
CURACION_DUPLICADOS_FALLOS_MAX_RELAJADA = _dup["fallos_max_relajada"]
CURACION_DUPLICADOS_BLOQUE_MAX_CASOS = _dup["bloque_max_casos"]
CURACION_DUPLICADOS_BLOQUE_AFECTADOS_MAX_PROP = _dup["bloque_afectados_max_prop"]
CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS = list(_dup["desplazamientos_dias"])
CURACION_DUPLICADOS_SEMILLA = _dup["semilla"]
CURACION_DUPLICADOS_MUESTRA_TOTAL = _dup["muestra_total"]
CURACION_DUPLICADOS_MUESTRA_ESTRICTA = _dup["muestra_estricta"]
CURACION_DUPLICADOS_MUESTRA_RELAJADA = _dup["muestra_relajada"]
CURACION_DUPLICADOS_MUESTRA_CASI = _dup["muestra_casi"]
CURACION_DUPLICADOS_CASI_FECHA_DIF_MIN_DIAS = _dup["casi_fecha_dif_min_dias"]
CURACION_DUPLICADOS_CASI_FECHA_DIF_MAX_DIAS = _dup["casi_fecha_dif_max_dias"]
CURACION_DUPLICADOS_CASI_FARMACOS_COMUNES_MIN = _dup["casi_farmacos_comunes_min"]
CURACION_DUPLICADOS_CASI_REACCIONES_COMUNES_MIN = _dup["casi_reacciones_comunes_min"]
CURACION_DUPLICADOS_ORDEN_INVERSO_CAMBIO_MAX = _dup["orden_inverso_cambio_max"]
CURACION_DUPLICADOS_PAIS_MIN_CASOS_EVALUABLES = _dup["pais_min_casos_evaluables"]
CURACION_DUPLICADOS_PRECISION_COTA_SUPERIOR_MIN = _dup["precision_cota_superior_min"]
CURACION_DUPLICADOS_AZAR_ESTRICTA_MAX = _dup["azar_estricta_max"]
CURACION_DUPLICADOS_NO_SE_SABE_MAX_PROP = _dup["no_se_sabe_max_prop"]
CURACION_DUPLICADOS_CASI_DUPLICADOS_ALARMA = _dup["casi_duplicados_alarma"]
CURACION_DUPLICADOS_PRECISION_AZAR_MARGEN = _dup["precision_azar_margen"]


def _validar_duplicados_tecnico(sec, duplicados):
    """Comprueba [curacion.duplicados_tecnico] (1.7): los parámetros de ejecución."""
    donde = "[curacion.duplicados_tecnico]"
    for clave in ("memoria_driver", "particiones_shuffle", "tramo_edad_meses", "casi_lote"):
        if clave not in sec:
            raise KeyError(f"config.toml: falta «{clave}» en {donde}")
    memoria = sec["memoria_driver"]
    if not isinstance(memoria, str) or not memoria.endswith("g") or not memoria[:-1].isdigit():
        raise ValueError(f"config.toml: «memoria_driver» de {donde} es un entero seguido de «g»")
    for clave in ("particiones_shuffle", "tramo_edad_meses", "casi_lote"):
        if isinstance(sec[clave], bool) or not isinstance(sec[clave], int) or sec[clave] <= 0:
            raise ValueError(f"config.toml: «{clave}» de {donde} tiene que ser un entero mayor que 0")
    # Basta con mirar los tramos vecinos si el ancho supera la tolerancia de edad.
    if not sec["tramo_edad_meses"] > duplicados["edad_dif_max_meses_relajada"]:
        raise ValueError(f"config.toml: «tramo_edad_meses» de {donde} tiene que superar "
                         "«edad_dif_max_meses_relajada»")


_validar_duplicados_tecnico(_cfg["curacion"]["duplicados_tecnico"], _dup)
_dup_tec = _cfg["curacion"]["duplicados_tecnico"]
CURACION_DUPLICADOS_TECNICO_MEMORIA_DRIVER = _dup_tec["memoria_driver"]
CURACION_DUPLICADOS_TECNICO_PARTICIONES_SHUFFLE = _dup_tec["particiones_shuffle"]
CURACION_DUPLICADOS_TECNICO_TRAMO_EDAD_MESES = _dup_tec["tramo_edad_meses"]
CURACION_DUPLICADOS_TECNICO_CASI_LOTE = _dup_tec["casi_lote"]


def _validar_controles(sec):
    """Comprueba tipos y rangos de [controles]; falla con un mensaje claro si no encajan."""
    esperados = {
        "historial_trimestres": int,
        "filas_factor_max": float,
        "nulos_dif_max": float,
        "codigo_min_reportes": int,
        "codigo_factor_max": float,
        "codigo_factor_aviso": float,
        "memoria_gb": (int, float),
        "filas_lote": int,
        "sumas_raw": str,
    }
    for clave, tipo in esperados.items():
        if clave not in sec:
            raise KeyError(f"config.toml: falta «{clave}» en [controles]")
        if isinstance(sec[clave], bool) or not isinstance(sec[clave], tipo):
            raise TypeError(f"config.toml: «{clave}» de [controles] tiene un tipo no válido")
    for clave in ("historial_trimestres", "filas_factor_max", "nulos_dif_max", "codigo_min_reportes",
                  "codigo_factor_max", "codigo_factor_aviso", "memoria_gb", "filas_lote"):
        if not sec[clave] > 0:
            raise ValueError(f"config.toml: «{clave}» de [controles] tiene que ser mayor que 0")
    for clave in ("filas_factor_max", "codigo_factor_max", "codigo_factor_aviso"):
        if not sec[clave] > 1:
            raise ValueError(f"config.toml: «{clave}» de [controles] tiene que ser mayor que 1")
    if not sec["codigo_factor_aviso"] <= sec["codigo_factor_max"]:
        raise ValueError("config.toml: «codigo_factor_aviso» no puede superar a «codigo_factor_max»")
    for clave in ("columnas_codigo", "age_cod_normalizados"):
        valor = sec.get(clave)
        if not isinstance(valor, list) or not valor or not all(isinstance(v, str) and v for v in valor):
            raise TypeError(f"config.toml: «{clave}» de [controles] tiene que ser una lista de textos no vacía")
    for c in sec["columnas_codigo"]:
        partes = c.split(".")
        if len(partes) != 2 or not all(partes):
            raise ValueError(f"config.toml: «columnas_codigo» de [controles] necesita la forma tabla.columna, no «{c}»")
        if partes[0] not in _TABLAS_CABECERA:
            raise ValueError(f"config.toml: la tabla de «{c}» en [controles] columnas_codigo no es de FAERS")
    cab = sec.get("cabeceras")
    if not isinstance(cab, dict):
        raise KeyError("config.toml: falta [controles.cabeceras]")
    if set(cab) != set(_TABLAS_CABECERA):
        raise ValueError(f"config.toml: [controles.cabeceras] tiene que traer exactamente {sorted(_TABLAS_CABECERA)}")
    for tabla, cabecera in cab.items():
        if not isinstance(cabecera, str) or not cabecera:
            raise TypeError(f"config.toml: la cabecera de «{tabla}» tiene que ser un texto no vacío")
    campos = ("control", "tabla", "columna", "codigo", "sentido", "motivo", "evidencia", "referencia")
    for a in sec.get("aceptados", []):
        for campo in campos:
            if not isinstance(a.get(campo), str) or not a[campo]:
                raise TypeError(f"config.toml: cada [[controles.aceptados]] necesita «{campo}» de texto no vacío")
        tr = a.get("trimestres")
        if not isinstance(tr, list) or not tr or not all(isinstance(t, str) and t for t in tr):
            raise TypeError("config.toml: «trimestres» de [[controles.aceptados]] tiene que ser una lista explícita de textos")
        if a["sentido"] not in _SENTIDOS_ACEPTACION:
            raise ValueError("config.toml: «sentido» de [[controles.aceptados]] tiene que ser «sube», «cae» o «ninguno»")
        if a.get("clase") not in _CLASES_ACEPTACION:
            raise ValueError("config.toml: «clase» de [[controles.aceptados]] tiene que ser A, B, C o D")


_validar_controles(_cfg["controles"])

# Controles por trimestre (0.6). Las sumas de raw van resueltas contra la raíz del
# repo (es un fichero versionado), no contra BASE.
CONTROLES_HISTORIAL_TRIMESTRES = _cfg["controles"]["historial_trimestres"]
CONTROLES_FILAS_FACTOR_MAX = _cfg["controles"]["filas_factor_max"]
CONTROLES_NULOS_DIF_MAX = _cfg["controles"]["nulos_dif_max"]
CONTROLES_CODIGO_MIN_REPORTES = _cfg["controles"]["codigo_min_reportes"]
CONTROLES_CODIGO_FACTOR_MAX = _cfg["controles"]["codigo_factor_max"]
CONTROLES_CODIGO_FACTOR_AVISO = _cfg["controles"]["codigo_factor_aviso"]
CONTROLES_COLUMNAS_CODIGO = list(_cfg["controles"]["columnas_codigo"])
CONTROLES_AGE_COD_NORMALIZADOS = list(_cfg["controles"]["age_cod_normalizados"])
CONTROLES_MEMORIA_GB = _cfg["controles"]["memoria_gb"]
CONTROLES_FILAS_LOTE = _cfg["controles"]["filas_lote"]
CONTROLES_SUMAS_RAW = str(RAIZ_REPO / _cfg["controles"]["sumas_raw"])
CONTROLES_CABECERAS = dict(_cfg["controles"]["cabeceras"])
CONTROLES_ACEPTADOS = [dict(a) for a in _cfg["controles"].get("aceptados", [])]


def _validar_rxnorm(sec):
    """Comprueba tipos y rangos de [rxnorm]; falla con un mensaje claro si no encajan."""
    esperados = {
        "url_base": str,
        "peticiones_por_segundo": (int, float),
        "reintentos": int,
        "espera_reintento_s": (int, float),
        "clave_max_caracteres": int,
        "timeout_s": (int, float),
        "max_bytes_respuesta": int,
        "cache": str,
        "equivalencias": str,
        "huella_hex": int,
        "fichero_max_kb": int,
        "cobertura_min": float,
        "h6_max": float,
        "memoria_gb": (int, float),
        "filas_lote": int,
        "censo_volumen_min": float,
        "h2_cota_min": float,
    }
    for clave, tipo in esperados.items():
        if clave not in sec:
            raise KeyError(f"config.toml: falta «{clave}» en [rxnorm]")
        if isinstance(sec[clave], bool) or not isinstance(sec[clave], tipo):
            raise TypeError(f"config.toml: «{clave}» de [rxnorm] tiene un tipo no válido")
    for clave in ("peticiones_por_segundo", "timeout_s", "max_bytes_respuesta", "huella_hex",
                  "fichero_max_kb", "memoria_gb", "filas_lote",
                  "espera_reintento_s", "clave_max_caracteres"):
        if not sec[clave] > 0:
            raise ValueError(f"config.toml: «{clave}» de [rxnorm] tiene que ser mayor que 0")
    if sec["reintentos"] < 0:
        raise ValueError("config.toml: «reintentos» de [rxnorm] no puede ser negativo")
    if not 0 < sec["cobertura_min"] <= 1:
        raise ValueError("config.toml: «cobertura_min» de [rxnorm] tiene que estar entre 0 (excluido) y 1")
    if not 0 < sec["h6_max"] <= 1:
        raise ValueError("config.toml: «h6_max» de [rxnorm] tiene que estar entre 0 (excluido) y 1")
    # La huella es un trozo de un sha256 (64 caracteres hexadecimales).
    if not 8 <= sec["huella_hex"] <= 64:
        raise ValueError("config.toml: «huella_hex» de [rxnorm] tiene que estar entre 8 y 64")
    # Solo HTTPS y sin barra final, para componer las rutas con f-strings.
    if not sec["url_base"].startswith("https://") or sec["url_base"].endswith("/"):
        raise ValueError("config.toml: «url_base» de [rxnorm] tiene que ser https y sin «/» final")
    for clave in ("cache", "equivalencias"):
        if not sec[clave].strip():
            raise ValueError(f"config.toml: «{clave}» de [rxnorm] no puede estar vacío")
    for clave in ("censo_volumen_min", "h2_cota_min"):
        if not 0 < sec[clave] <= 1:
            raise ValueError(f"config.toml: «{clave}» de [rxnorm] tiene que estar entre 0 (excluido) y 1")
    for clave in ("palabras_forma", "palabras_sal"):
        palabras = sec.get(clave)
        if palabras is None:
            raise KeyError(f"config.toml: falta «{clave}» en [rxnorm]")
        if not isinstance(palabras, list) or not palabras or not all(isinstance(p, str) and p for p in palabras):
            raise TypeError(f"config.toml: «{clave}» de [rxnorm] tiene que ser una lista de textos no vacía")
        if any(p != p.strip().lower() or " " in p for p in palabras):
            raise ValueError(f"config.toml: cada palabra de «{clave}» tiene que ir en minúsculas, sin espacios")
        if len(set(palabras)) != len(palabras):
            raise ValueError(f"config.toml: «{clave}» de [rxnorm] tiene palabras repetidas")


_validar_rxnorm(_cfg["rxnorm"])

# Normalización con RxNorm (1.1). Las equivalencias son datos versionados: van
# resueltas contra la raíz del repo, no contra BASE. PHARMASIGNAL_EQUIVALENCIAS
# las sobreescribe, solo para la prueba de referencia.
RXNORM_URL_BASE = _cfg["rxnorm"]["url_base"]
RXNORM_PETICIONES_POR_SEGUNDO = _cfg["rxnorm"]["peticiones_por_segundo"]
RXNORM_REINTENTOS = _cfg["rxnorm"]["reintentos"]
RXNORM_ESPERA_REINTENTO_S = _cfg["rxnorm"]["espera_reintento_s"]
RXNORM_CLAVE_MAX_CARACTERES = _cfg["rxnorm"]["clave_max_caracteres"]
RXNORM_TIMEOUT_S = _cfg["rxnorm"]["timeout_s"]
RXNORM_MAX_BYTES_RESPUESTA = _cfg["rxnorm"]["max_bytes_respuesta"]
RXNORM_CACHE = str(Path(_cfg["rxnorm"]["cache"]).expanduser())
RXNORM_EQUIVALENCIAS = str(
    Path(os.environ.get("PHARMASIGNAL_EQUIVALENCIAS") or RAIZ_REPO / _cfg["rxnorm"]["equivalencias"]).expanduser()
)
RXNORM_HUELLA_HEX = _cfg["rxnorm"]["huella_hex"]
RXNORM_FICHERO_MAX_KB = _cfg["rxnorm"]["fichero_max_kb"]
RXNORM_PALABRAS_FORMA = list(_cfg["rxnorm"]["palabras_forma"])
RXNORM_COBERTURA_MIN = _cfg["rxnorm"]["cobertura_min"]
RXNORM_H6_MAX = _cfg["rxnorm"]["h6_max"]
RXNORM_MEMORIA_GB = _cfg["rxnorm"]["memoria_gb"]
RXNORM_FILAS_LOTE = _cfg["rxnorm"]["filas_lote"]
# Censo de H2 tras C2 (condición C5 de la 1.1): palabras de sal de la regla trivial, volumen
# mínimo clasificado y cota mínima de H2.
RXNORM_PALABRAS_SAL = list(_cfg["rxnorm"]["palabras_sal"])
RXNORM_CENSO_VOLUMEN_MIN = _cfg["rxnorm"]["censo_volumen_min"]
RXNORM_H2_COTA_MIN = _cfg["rxnorm"]["h2_cota_min"]
