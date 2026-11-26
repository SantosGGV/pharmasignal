"""
consulta.py

Consultas de solo lectura sobre las tablas Delta, sin Spark (tarea 0.14). Es la
herramienta del agente cientifico para comprobar hipótesis sin tocar nada.

    python scripts/ciencia/consulta.py oro/senales_prr_ror --esquema
    python scripts/ciencia/consulta.py oro/senales_prr_ror --agrupar es_senal ror_significativo
    python scripts/ciencia/consulta.py oro/senales_prr_ror --filtro "a >= 20" --suma a --media prr
    python scripts/ciencia/consulta.py plata/demo_curado --version 3 --agrupar reporter_country

Lee con deltalake por lotes ([ciencia] filas_lote) y solo imprime resultados
agregados: número de filas por grupo y, si se piden, suma, media, mínimo y
máximo de columnas. Nunca saca filas sueltas: para si hay más de
[ciencia] grupos_max grupos. Para también si el pico de memoria del proceso
supera [ciencia] memoria_gb (6 GB por defecto). No escribe en ningún sitio;
solo coge el candado del lanzador, para no correr a la vez que Spark.

Los filtros son «columna operador valor», con ==, !=, <, <=, > o >=; el valor
se convierte al tipo de la columna. No se evalúa ningún código.

Códigos de salida: 0 bien, 2 de uso, 3 tope de memoria o de grupos superado,
75 candado ocupado.
"""

import argparse
import os
import re
import resource
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config, lanzador  # noqa: E402

SALIDA_TOPE = 3
TABLA = re.compile(r"^(bronce|plata|oro)/([a-z0-9_]+)$")
FILTRO = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(==|!=|<=|>=|<|>)\s*(.+?)\s*$")
OPERADORES = {"==": pc.equal, "!=": pc.not_equal, "<": pc.less, "<=": pc.less_equal,
              ">": pc.greater, ">=": pc.greater_equal}


class ErrorDeUso(Exception):
    pass


class TopeSuperado(Exception):
    pass


def rutas_de_capas():
    return {"bronce": config.RUTAS_BRONCE, "plata": config.RUTAS_PLATA, "oro": config.RUTAS_ORO}


def ruta_tabla(nombre, rutas):
    """«capa/tabla» → ruta absoluta, solo dentro de las capas de config.toml."""
    encontrado = TABLA.match(nombre)
    if not encontrado:
        raise ErrorDeUso(f"tabla «{nombre}»: se escribe capa/tabla, con capa bronce, plata u oro")
    ruta = Path(rutas[encontrado.group(1)]) / encontrado.group(2)
    if not (ruta / "_delta_log").is_dir():
        raise ErrorDeUso(f"no existe la tabla Delta {nombre}")
    return ruta


def expresion_de_filtros(filtros, esquema):
    """Convierte los filtros de texto en una expresión de pyarrow, sin evaluar código."""
    expresion = None
    for texto in filtros:
        encontrado = FILTRO.match(texto)
        if not encontrado:
            raise ErrorDeUso(f"filtro «{texto}»: se escribe «columna operador valor»")
        columna, operador, valor = encontrado.groups()
        if columna not in esquema.names:
            raise ErrorDeUso(f"filtro «{texto}»: la columna {columna} no existe")
        valor = valor.strip("'\"")
        try:
            escalar = pc.cast(pa.scalar(valor), esquema.field(columna).type)
        except (pa.ArrowInvalid, pa.ArrowNotImplementedError) as e:
            raise ErrorDeUso(f"filtro «{texto}»: el valor no es del tipo de {columna}") from e
        parte = OPERADORES[operador](pc.field(columna), escalar)
        expresion = parte if expresion is None else expresion & parte
    return expresion


def pico_memoria_gb():
    """Pico de memoria residente del proceso, en GB (ru_maxrss va en KB en Linux)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 ** 2


def _parciales(lote, agrupar, medidas):
    pedidas = [([], "count_all")]
    for columna in medidas:
        pedidas += [(columna, "sum"), (columna, "count"), (columna, "min"), (columna, "max")]
    return lote.group_by(agrupar).aggregate(pedidas)


def _reducir(parciales, agrupar, medidas):
    """Junta agregados parciales en uno, con las mismas columnas que _parciales."""
    pedidas = [("count_all", "sum")]
    for columna in medidas:
        pedidas += [(f"{columna}_sum", "sum"), (f"{columna}_count", "sum"),
                    (f"{columna}_min", "min"), (f"{columna}_max", "max")]
    junto = pa.concat_tables(parciales).group_by(agrupar).aggregate(pedidas)
    # group_by añade el sufijo de la agregación («a_sum_sum»): se le quita.
    return junto.rename_columns([n.rsplit("_", 1)[0] if n not in agrupar else n
                                 for n in junto.column_names])


def consultar(ruta, version=None, agrupar=(), filtros=(), medidas=(),
              filas_lote=None, grupos_max=None, memoria_gb=None):
    """Agrega una tabla Delta por lotes. Devuelve un pyarrow.Table con una fila por grupo."""
    from deltalake import DeltaTable
    filas_lote = filas_lote or config.CIENCIA_FILAS_LOTE
    grupos_max = grupos_max or config.CIENCIA_GRUPOS_MAX
    memoria_gb = memoria_gb or config.CIENCIA_MEMORIA_GB
    dataset = DeltaTable(str(ruta), version=version).to_pyarrow_dataset()
    agrupar, medidas = list(agrupar), list(medidas)
    for columna in agrupar + medidas:
        if columna not in dataset.schema.names:
            raise ErrorDeUso(f"la columna {columna} no existe")
    if set(agrupar) & set(medidas):
        raise ErrorDeUso("una columna no puede ir a la vez en --agrupar y en --suma")
    for columna in medidas:
        tipo = dataset.schema.field(columna).type
        if not (pa.types.is_integer(tipo) or pa.types.is_floating(tipo) or pa.types.is_decimal(tipo)):
            raise ErrorDeUso(f"la columna {columna} no es numérica")
    filtro = expresion_de_filtros(filtros, dataset.schema)
    parciales = []
    for lote in dataset.to_batches(columns=agrupar + medidas, filter=filtro, batch_size=filas_lote):
        tabla = pa.Table.from_batches([lote])
        if tabla.num_rows:
            parciales.append(_parciales(tabla.select(agrupar + medidas), agrupar, medidas))
        if len(parciales) > 1:
            parciales = [_reducir(parciales, agrupar, medidas)]
        if parciales and parciales[0].num_rows > grupos_max:
            raise TopeSuperado(f"más de {grupos_max} grupos: agrupa por menos columnas o filtra antes")
        if pico_memoria_gb() > memoria_gb:
            raise TopeSuperado(f"el pico de memoria supera {memoria_gb} GB: filtra o agrupa por menos")
    if not parciales:
        return pa.table({**{c: pa.array([], dataset.schema.field(c).type) for c in agrupar},
                         "filas": pa.array([], pa.int64())})
    resultado = _reducir(parciales, agrupar, medidas)
    resultado = resultado.rename_columns(["filas" if n == "count_all" else n for n in resultado.column_names])
    for columna in medidas:
        suma, cuenta = resultado[f"{columna}_sum"], resultado[f"{columna}_count"]
        resultado = resultado.append_column(f"{columna}_media", pc.divide(pc.cast(suma, pa.float64()), cuenta))
    return resultado.sort_by([("filas", "descending")] + [(c, "ascending") for c in agrupar])


def imprimir(resultado, limite):
    filas = resultado.num_rows
    print(resultado.slice(0, limite).to_pandas().to_string(index=False))
    if filas > limite:
        print(f"… {filas - limite} grupos más (--limite para ver más).")
    print(f"\n{filas} grupos; {pc.sum(resultado['filas']).as_py() or 0:,} filas en total. "
          f"Pico de memoria: {pico_memoria_gb():.2f} GB.")


def main(argv=None, candado=None, rutas=None):
    parser = argparse.ArgumentParser(prog="python scripts/ciencia/consulta.py",
                                     description="Consultas agregadas de solo lectura sobre las tablas Delta.")
    parser.add_argument("tabla", help="capa/tabla, p. ej. oro/senales_prr_ror")
    parser.add_argument("--version", type=int, help="versión Delta (por defecto, la última)")
    parser.add_argument("--esquema", action="store_true", help="solo enseña columnas, tipos y versión")
    parser.add_argument("--agrupar", nargs="+", default=[], metavar="COLUMNA")
    parser.add_argument("--filtro", action="append", default=[], help="«columna operador valor»; se repite")
    parser.add_argument("--suma", "--media", nargs="+", default=[], dest="medidas", metavar="COLUMNA",
                        help="columnas numéricas: suma, media, mínimo y máximo")
    parser.add_argument("--limite", type=int, default=config.CIENCIA_LIMITE_FILAS)
    args = parser.parse_args(argv)

    try:
        ruta = ruta_tabla(args.tabla, rutas or rutas_de_capas())
    except ErrorDeUso as e:
        print(f"Error: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    candado = config.LANZADOR_CANDADO if candado is None else candado
    try:
        fd, quien = lanzador.coger_candado(candado)
    except lanzador.CandadoInseguro as e:
        print(f"Error: candado inseguro: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    if fd is None:
        print(f"El lanzador está en marcha ({quien}): la consulta espera a que termine.", file=sys.stderr)
        return lanzador.SALIDA_OCUPADO
    try:
        lanzador.anotar_candado(fd, f"pid={os.getpid()} consulta")
        if args.esquema:
            from deltalake import DeltaTable
            dt = DeltaTable(str(ruta), version=args.version)
            print(f"{args.tabla} · versión Delta {dt.version()}")
            for campo in dt.to_pyarrow_dataset().schema:
                print(f"  {campo.name}: {campo.type}")
            return 0
        resultado = consultar(ruta, args.version, args.agrupar, args.filtro, args.medidas)
        print(f"{args.tabla} · versión {args.version if args.version is not None else 'última'}")
        imprimir(resultado, args.limite)
        return 0
    except ErrorDeUso as e:
        print(f"Error: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    except TopeSuperado as e:
        print(f"Parada: {e}", file=sys.stderr)
        return SALIDA_TOPE
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
