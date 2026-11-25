import os
import sys
from pathlib import Path
import argostranslate.translate as tr
import pandas as pd
from deltalake import DeltaTable, write_deltalake

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello

# Sello «manual» (0.4): este script queda fuera del lanzador ([[lanzador.fuera]]),
# así que crea su propio id de ejecución y lee el commit de git él mismo.
ejecucion = sello.Ejecucion.manual(__file__)

PLATA = config.RUTAS_PLATA
FUENTES = [("reac_curado", "pt_norm"), ("indi_curado", "indi_pt_norm")]

terminos = set()
for tabla, col in FUENTES:
    ruta = f"{PLATA}/{tabla}"
    if not os.path.isdir(ruta):
        print(f"AVISO: falta {tabla}"); continue
    # Versión fijada y anotada como entrada del sello.
    s = DeltaTable(ruta, version=ejecucion.anotar(ruta)).to_pandas(columns=[col])[col].dropna().astype(str)
    terminos |= set(s.str.lower().unique())

terminos = sorted(terminos)
print(f"Traduciendo {len(terminos):,} términos EN→ES…")
filas = [{"term_en": x, "term_es": tr.translate(x, "en", "es")} for x in terminos]
write_deltalake(f"{PLATA}/trad_terminos", pd.DataFrame(filas), mode="overwrite",
                commit_properties=ejecucion.commit_properties())
print("Guardado en plata/trad_terminos")
# Segundo anclaje: la ejecución manual también queda en la tabla de ejecuciones.
sello.anotar_ejecucion(config.RUTAS_EJECUCIONES, ejecucion.ejecucion, "manual", ejecucion.commit,
                       ejecucion.sucio, "manual", 0,
                       sello.tablas_de_ejecucion(ejecucion.ejecucion, [PLATA]), ejecucion.script)
print(f"Ejecución manual {ejecucion.ejecucion} anotada")