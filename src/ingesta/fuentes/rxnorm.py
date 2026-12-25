"""
rxnorm.py

Normalización de nombres de fármaco por principio activo de RxNorm (tarea 1.1).
Enlaza la limpieza de la curación con RxNav (rxnav.py) y con el diccionario
versionado (equivalencias.py). Todo parámetro sale de [rxnorm] de config.toml.

Cascada cerrada (dictamen previo de la 1.1, D3), con el primer paso que resuelve:
1. prod_ai normalizado, exacto. Si es una combinación (separada por «\\»), cada
   componente se busca por separado y todos deben dar principio activo (todo o
   nada); la combinación se identifica con su MIN de RxNorm.
2. drugname_norm, exacto.
3. drugname_norm sin las palabras de forma de config.RXNORM_PALABRAS_FORMA.
Sin búsqueda aproximada. Un nombre con más de un principio activo es ambiguo y
queda sin mapear; si prod_ai y el nombre discrepan, gana prod_ai y se marca
«conflicto». Los términos de RxNorm se resuelven a IN (o MIN) solo por las
relaciones que da RxNorm; nada de heurística propia. Un PIN (ingrediente con sal o éster)
se resuelve a su IN sin mirar los MIN: son las combinaciones en que aparece su ingrediente.
Para una marca o un producto, en cambio, más de un MIN o un MIN con otros ingredientes es ambiguo.

Un principio activo agrupado no dice nada de causalidad, y una combinación no se
reparte entre sus componentes (limitación declarada en docs/criterio.md).
"""

import re
import time

import config

from . import equivalencias, rxnav

CAMPO_PROD_AI = "prod_ai"
CAMPO_NOMBRE = "drugname_norm"
CAMPOS = (CAMPO_PROD_AI, CAMPO_NOMBRE)
SEPARADOR_COMBINACION = "\\"
SUFIJO_NORMALIZADA = "_norm"

OK = "ok"
AMBIGUO = "ambiguo"
SIN_PA = "sin_pa"
# Un ambiguo se guarda en el diccionario con rxcui_pa 0 (RxNorm no lo usa) y método «ambiguo».
RXCUI_AMBIGUO = "0"
# Término de RxNorm de un ingrediente con sal o éster («metformin hydrochloride»): se resuelve a su IN.
TTY_PIN = "PIN"
METODO_AMBIGUO = "ambiguo"

_RE_ESPACIOS = re.compile(r"\s+")
_COMILLAS = "\"'`“”‘’"


# --- claves ---------------------------------------------------------------
def normalizar_clave(texto):
    """Minúsculas, espacios colapsados y sin comillas de borde. None si queda vacío o no es un nombre."""
    if not isinstance(texto, str):
        return None
    t = _RE_ESPACIOS.sub(" ", texto.lower()).strip().strip(_COMILLAS).strip()
    if not t or len(t) > config.RXNORM_CLAVE_MAX_CARACTERES:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in t):
        return None
    return t


def clave_prod_ai(texto):
    """
    Clave de un prod_ai: cada componente normalizado y, si hay varios, ordenados y
    sin repetir, para que el orden de la combinación no cambie la clave.
    """
    if not isinstance(texto, str):
        return None
    partes = [normalizar_clave(p) for p in texto.split(SEPARADOR_COMBINACION)]
    partes = sorted({p for p in partes if p})
    if not partes:
        return None
    clave = SEPARADOR_COMBINACION.join(partes)
    return clave if len(clave) <= config.RXNORM_CLAVE_MAX_CARACTERES else None


def quitar_formas(nombre):
    """
    Nombre sin palabras de forma, o None si no hay nada que quitar. Solo palabras
    completas, nunca la primera y nunca si el resultado quedaría vacío.
    """
    palabras = nombre.split(" ")
    formas = set(config.RXNORM_PALABRAS_FORMA)
    resto = [palabras[0]] + [p for p in palabras[1:] if p not in formas]
    if len(resto) == len(palabras):
        return None
    return " ".join(resto)


def candidatos(filas):
    """
    Claves distintas que hay que resolver, a partir de filas (drugname_norm,
    prod_ai, n) con n el número de filas PS. Devuelve [(clave, campo, n)] por
    volumen descendente y, a igual volumen, por clave y campo (determinista).
    """
    volumen = {}
    for nombre, prod_ai, n in filas:
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ValueError("El volumen de una fila tiene que ser un entero no negativo")
        for clave, campo in ((normalizar_clave(nombre), CAMPO_NOMBRE), (clave_prod_ai(prod_ai), CAMPO_PROD_AI)):
            if clave:
                volumen[(clave, campo)] = volumen.get((clave, campo), 0) + n
    return [(c, campo, n) for (c, campo), n in sorted(volumen.items(), key=lambda kv: (-kv[1], kv[0]))]


# --- resolución -------------------------------------------------------------
def _resultado(estado, rxcui_pa=None, metodo=None, ingredientes=None):
    return {"estado": estado, "rxcui_pa": rxcui_pa, "metodo": metodo, "ingredientes": ingredientes or {}}


class Resolutor:
    """Resuelve claves a principio activo con un cliente de RxNav ya con la versión fijada."""

    def __init__(self, cliente):
        self._c = cliente

    def _principio(self, rxcui):
        """(estado, rxcui_pa, {rxcui_IN: nombre}) de un RxCUI; solo conceptos vigentes."""
        props = self._c.propiedades(rxcui)
        if props is None or props["suppress"] != "N":
            return SIN_PA, None, {}
        if props["tty"] == "IN":
            return OK, rxcui, {rxcui: props["name"]}
        rel = self._c.relacionados(rxcui, ("IN", "MIN"))
        ins = dict(rel.get("IN", []))
        mins = dict(rel.get("MIN", []))
        if props["tty"] == "MIN":
            return (OK, rxcui, ins) if ins else (SIN_PA, None, {})
        if props["tty"] == TTY_PIN:
            # Un PIN (p. ej. «metformin hydrochloride») va a su IN por las relaciones de RxNorm. Los MIN
            # que le salgan son las combinaciones en que aparece su ingrediente, no del nombre: no se
            # miran (dictamen final de la 1.1, 4.1 y C2). Con más de un IN, ambiguo.
            if len(ins) == 1:
                ((id_in, nombre),) = ins.items()
                return OK, id_in, {id_in: nombre}
            return (AMBIGUO if ins else SIN_PA), None, {}
        if len(mins) > 1:
            return AMBIGUO, None, {}
        if len(mins) == 1:
            (id_min,) = mins
            ins_min = dict(self._c.relacionados(id_min, ("IN",)).get("IN", []))
            if not ins_min or set(ins_min) != set(ins):
                return AMBIGUO, None, {}
            return OK, id_min, ins_min
        if len(ins) == 1:
            ((id_in, nombre),) = ins.items()
            return OK, id_in, {id_in: nombre}
        return (AMBIGUO if ins else SIN_PA), None, {}

    def _por_nombre(self, nombre):
        """Resuelve un nombre: exacto y, si no hay nada, normalizado de cadena. -> (estado, pa, ins, normalizada)."""
        for busqueda in rxnav.BUSQUEDAS_PERMITIDAS:
            ids = self._c.rxcui_por_cadena(nombre, busqueda)
            if ids:
                break
        else:
            return SIN_PA, None, {}, False
        normalizada = busqueda == rxnav.BUSQUEDA_NORMALIZADA
        encontrados = {}
        for rxcui in sorted(set(ids)):
            estado, pa, ins = self._principio(rxcui)
            if estado == AMBIGUO:
                return AMBIGUO, None, {}, normalizada
            if estado == OK:
                encontrados[pa] = ins
        if len(encontrados) > 1:
            return AMBIGUO, None, {}, normalizada
        if not encontrados:
            return SIN_PA, None, {}, normalizada
        ((pa, ins),) = encontrados.items()
        return OK, pa, ins, normalizada

    def _combinacion(self, partes):
        """Todo o nada: cada componente da principio activo y el conjunto tiene un MIN en RxNorm."""
        ingredientes = {}
        normalizada = False
        for parte in partes:
            estado, _, ins, norm = self._por_nombre(parte)
            if estado != OK:
                return estado, None, {}, False
            ingredientes.update(ins)
            normalizada = normalizada or norm
        if len(ingredientes) == 1:
            ((id_in, _),) = ingredientes.items()
            return OK, id_in, ingredientes, normalizada
        nombre_min = equivalencias.unir_unidad(ingredientes.values())
        if len(nombre_min) > config.RXNORM_CLAVE_MAX_CARACTERES:
            return SIN_PA, None, {}, False
        for rxcui in sorted(set(self._c.rxcui_por_cadena(nombre_min, rxnav.BUSQUEDA_EXACTA))):
            props = self._c.propiedades(rxcui)
            if props is None or props["tty"] != "MIN" or props["suppress"] != "N":
                continue
            estado, pa, ins = self._principio(rxcui)
            if estado == OK and set(ins) == set(ingredientes):
                return OK, pa, ins, normalizada
        return SIN_PA, None, {}, False

    def resolver(self, clave, campo):
        """Resultado de una clave: dict con estado, rxcui_pa, metodo e ingredientes."""
        if campo == CAMPO_PROD_AI:
            partes = clave.split(SEPARADOR_COMBINACION)
            if len(partes) == 1:
                estado, pa, ins, norm = self._por_nombre(clave)
            else:
                estado, pa, ins, norm = self._combinacion(partes)
            if estado != OK:
                return _resultado(estado)
            return _resultado(OK, pa, CAMPO_PROD_AI + (SUFIJO_NORMALIZADA if norm else ""), ins)
        if campo != CAMPO_NOMBRE:
            raise ValueError(f"Campo desconocido: {campo!r}")
        estado, pa, ins, norm = self._por_nombre(clave)
        if estado == AMBIGUO:
            return _resultado(AMBIGUO)
        sin_forma = quitar_formas(clave)
        if estado == OK:
            if sin_forma is not None:
                e3, pa3, _, _ = self._por_nombre(sin_forma)
                if e3 == OK and pa3 != pa:
                    return _resultado(AMBIGUO)
            return _resultado(OK, pa, "nombre" + (SUFIJO_NORMALIZADA if norm else ""), ins)
        if sin_forma is None:
            return _resultado(SIN_PA)
        e3, pa3, ins3, norm3 = self._por_nombre(sin_forma)
        if e3 != OK:
            return _resultado(e3)
        return _resultado(OK, pa3, "nombre_sin_forma" + (SUFIJO_NORMALIZADA if norm3 else ""), ins3)


def descargar(cliente, lista_candidatos, version_esperada=None, progreso=None):
    """
    Resuelve todos los candidatos contra RxNav (con la versión fijada) y devuelve
    un dict con: version, equivalencias [(clave, campo, rxcui_pa, metodo)],
    unidades {rxcui_pa: [nombres IN]} y cuentas por campo y estado. Los ambiguos
    entran en las equivalencias como (clave, campo, "0", "ambiguo"); los sin
    principio activo no entran. La descarga real la
    lanza una orden aparte, no esta función por sí sola.
    """
    version = cliente.fijar_version(version_esperada)
    resolutor = Resolutor(cliente)
    filas = []
    unidades = {}
    cuentas = {campo: {OK: 0, AMBIGUO: 0, SIN_PA: 0} for campo in CAMPOS}
    for i, (clave, campo, _n) in enumerate(lista_candidatos, start=1):
        r = resolutor.resolver(clave, campo)
        cuentas[campo][r["estado"]] += 1
        if r["estado"] == AMBIGUO:
            filas.append((clave, campo, RXCUI_AMBIGUO, METODO_AMBIGUO))
        elif r["estado"] == OK:
            filas.append((clave, campo, r["rxcui_pa"], r["metodo"]))
            nombres = sorted(r["ingredientes"].values())
            if unidades.setdefault(r["rxcui_pa"], nombres) != nombres:
                raise rxnav.ErrorRxNav(f"RxCUI {r['rxcui_pa']} con dos listas de ingredientes distintas")
        if progreso is not None:
            progreso(i, len(lista_candidatos))
    cliente.comprobar_version()
    return {"version": version, "equivalencias": filas, "unidades": unidades, "cuentas": cuentas}


def construir(directorio, descarga, fecha):
    """Escribe el diccionario versionado a partir de lo que devuelve `descargar`."""
    return equivalencias.escribir(
        directorio, descarga["equivalencias"], descarga["unidades"], descarga["version"], fecha
    )


# --- asignación y cobertura --------------------------------------------------
def asignar(nombre, prod_ai, tabla):
    """
    Principio activo de una fila según la tabla de equivalencias de `leer`
    ({(huella, campo): (rxcui_pa, metodo)}). Devuelve (rxcui_pa, origen) con origen
    en {prod_ai, nombre, nombre_sin_forma, conflicto}, (None, "ambiguo") si no hay
    principio activo pero alguna de las dos claves era ambigua, o None si no hay.
    Un ambiguo no da principio activo y deja seguir la cascada. «conflicto» es
    prod_ai y nombre en desacuerdo: gana prod_ai.
    """
    k_pa = clave_prod_ai(prod_ai)
    k_nombre = normalizar_clave(nombre)
    por_pa = tabla.get((equivalencias.huella(k_pa), CAMPO_PROD_AI)) if k_pa else None
    por_nombre = tabla.get((equivalencias.huella(k_nombre), CAMPO_NOMBRE)) if k_nombre else None
    amb_pa = bool(por_pa) and por_pa[1] == METODO_AMBIGUO
    amb_nombre = bool(por_nombre) and por_nombre[1] == METODO_AMBIGUO
    if amb_pa:
        por_pa = None
    if amb_nombre:
        por_nombre = None
    if por_pa:
        if por_nombre and por_nombre[0] != por_pa[0]:
            return por_pa[0], "conflicto"
        return por_pa[0], CAMPO_PROD_AI
    if por_nombre:
        origen = "nombre_sin_forma" if por_nombre[1].startswith("nombre_sin_forma") else "nombre"
        return por_nombre[0], origen
    if amb_pa or amb_nombre:
        return None, METODO_AMBIGUO
    return None


def cobertura(filas, tabla):
    """
    Cobertura de las filas PS (nombre, prod_ai, n) por la tabla de equivalencias.
    Nada se excluye del denominador (dictamen, amenaza 13). Devuelve filas totales
    y cubiertas, la proporción, si cumple config.RXNORM_COBERTURA_MIN, las filas por
    origen y, para H6, las filas que mapean por prod_ai y por nombre y cuántas
    discrepan. Solo agregados.
    """
    total = cubiertas = solapadas = conflictos = 0
    claves = claves_cubiertas = 0
    por_origen = {}
    vistas = set()
    for nombre, prod_ai, n in filas:
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ValueError("El volumen de una fila tiene que ser un entero no negativo")
        total += n
        asignado = asignar(nombre, prod_ai, tabla)
        cubierta = asignado is not None and asignado[0] is not None
        par = (normalizar_clave(nombre), clave_prod_ai(prod_ai))
        if par not in vistas:
            vistas.add(par)
            claves += 1
            claves_cubiertas += cubierta
        if not cubierta:
            continue
        cubiertas += n
        por_origen[asignado[1]] = por_origen.get(asignado[1], 0) + n
        k_pa, k_nombre = clave_prod_ai(prod_ai), normalizar_clave(nombre)
        e_pa = tabla.get((equivalencias.huella(k_pa), CAMPO_PROD_AI)) if k_pa else None
        e_nombre = tabla.get((equivalencias.huella(k_nombre), CAMPO_NOMBRE)) if k_nombre else None
        if e_pa and e_nombre and METODO_AMBIGUO not in (e_pa[1], e_nombre[1]):
            solapadas += n
            conflictos += n if asignado[1] == "conflicto" else 0
    proporcion = cubiertas / total if total else 0.0
    return {
        "filas_total": total,
        "filas_con_pa": cubiertas,
        "cobertura": proporcion,
        "cumple": total > 0 and proporcion >= config.RXNORM_COBERTURA_MIN,
        "por_origen": dict(sorted(por_origen.items())),
        "claves_total": claves,
        "claves_con_pa": claves_cubiertas,
        "filas_solapadas": solapadas,
        "filas_conflicto": conflictos,
        "tasa_conflicto": conflictos / solapadas if solapadas else 0.0,
    }


def contrato(directorio=None, exigir_version=False):
    """
    Comprueba el contrato del diccionario: formato, orden, sumas sha256 y, si se
    pide, que la versión de RxNorm ya esté fijada. Falla con ValueError y devuelve
    el meta si todo cumple. El contrato de las respuestas de RxNav está en
    rxnav.CONTRATO y lo aplican los validadores de rxnav.py.
    """
    meta = equivalencias.verificar(directorio if directorio is not None else config.RXNORM_EQUIVALENCIAS)
    if exigir_version and meta["version_rxnorm"] == "pendiente":
        raise ValueError("El diccionario todavía no tiene versión de RxNorm fijada")
    return meta


# --- orden de línea de comandos ---------------------------------------------
def filas_ps(carpeta_drug_curado):
    """
    Filas PS de drug_curado agrupadas por (drugname_norm, prod_ai_norm): devuelve
    [(drugname_norm, prod_ai_norm, n)]. Lee con deltalake por lotes, sin Spark, y
    solo agregados salen de aquí.
    """
    from collections import Counter

    from deltalake import DeltaTable

    cuenta = Counter()
    conjunto = DeltaTable(str(carpeta_drug_curado)).to_pyarrow_dataset()
    for lote in conjunto.to_batches(columns=["role_cod", "drugname_norm", "prod_ai_norm"], batch_size=1_000_000):
        roles = lote.column("role_cod").to_pylist()
        nombres = lote.column("drugname_norm").to_pylist()
        pas = lote.column("prod_ai_norm").to_pylist()
        for rol, nombre, pa in zip(roles, nombres, pas):
            if rol == "PS":
                cuenta[(nombre, pa)] += 1
    return [(nombre, pa, n) for (nombre, pa), n in cuenta.items()]


def main(argv=None):
    import argparse
    import json
    from datetime import date

    ap = argparse.ArgumentParser(description="Construye el diccionario de equivalencias de principio activo (1.1)")
    ap.add_argument("--drug-curado", required=True, help="carpeta Delta de plata/drug_curado")
    ap.add_argument("--salida", default=None, help="carpeta del diccionario (por defecto, la de config)")
    ap.add_argument("--solo-candidatos", action="store_true", help="solo cuenta los candidatos")
    ap.add_argument("--version-esperada", default=None,
                    help="versión de RxNorm que tiene que servir RxNav (si no, se para antes de pedir nada)")
    args = ap.parse_args(argv)

    filas = filas_ps(args.drug_curado)
    lista = candidatos(filas)
    print(f"Filas PS: {sum(n for _, _, n in filas):,}; combinaciones: {len(filas):,}; "
          f"claves a resolver: {len(lista):,}", flush=True)
    if args.solo_candidatos:
        return 0
    cliente = rxnav.Cliente()
    inicio = time.monotonic()

    def progreso(i, total):
        if i % 500 == 0 or i == total:
            print(f"  {i:,}/{total:,} ({time.monotonic() - inicio:.0f} s, peticiones {cliente.peticiones:,}, "
                  f"caché {cliente.aciertos_cache:,})", flush=True)

    descarga = descargar(cliente, lista, version_esperada=args.version_esperada, progreso=progreso)
    salida = args.salida if args.salida is not None else config.RXNORM_EQUIVALENCIAS
    construir(salida, descarga, date.today().isoformat())
    tabla = equivalencias.leer(salida)[0]
    resumen = cobertura(filas, tabla)
    print(json.dumps({"version_rxnorm": descarga["version"], "cuentas": descarga["cuentas"],
                      "unidades": len(descarga["unidades"]), "cobertura": resumen}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
