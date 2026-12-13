"""H7 con detalle: reaparecidos y semantica B, sin Spark (sigue a medir_1_0.py).

    python scripts/ciencia/medir_1_0_h7.py <data_antes> <data_despues> <salida.json>

Se lanza a mano, nunca desde el lanzador: coge el candado del pipeline y solo
lee. «Después» debe ser una base aparte (PHARMASIGNAL_BASE). Las rutas van por
argumento y el repositorio se deduce de la ubicación del script.
"""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd, pyarrow.compute as pc
from deltalake import DeltaTable
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import lanzador, config
A = Path(sys.argv[1]); D = Path(sys.argv[2])
fd, q = lanzador.coger_candado(config.LANZADOR_CANDADO)
assert fd is not None, q
def T(b, r, c=None, f=None): return DeltaTable(str(b / r)).to_pyarrow_dataset().to_table(columns=c, filter=f).to_pandas()
dl = T(D, "bronce/deleted"); L = set(dl["caseid"])
bd = T(D, "bronce/demo", ["caseid", "primaryid", "trimestre"])
prim = dl.groupby("caseid")["trimestre_lista"].min()
en = bd[bd["caseid"].isin(L)]
mx = en.groupby("caseid")["trimestre"].max()
reap = sorted(c for c in mx.index if mx[c] > prim[c])
da = T(A, "plata/demo_curado", ["caseid", "primaryid", "trimestre"])
pr = set(da[da["caseid"].isin(reap)]["primaryid"])
print("reaparecidos", len(reap), "primaryid", len(pr))
f = pc.field("primaryid").isin(sorted(pr))
dr = DeltaTable(str(A / "plata/drug_curado")).to_pyarrow_dataset().to_table(columns=["primaryid", "drugname_norm", "rol"], filter=f & (pc.field("rol") == "PS")).to_pandas()[["primaryid", "drugname_norm"]].drop_duplicates()
re = DeltaTable(str(A / "plata/reac_curado")).to_pyarrow_dataset().to_table(columns=["primaryid", "pt_norm"], filter=f).to_pandas().drop_duplicates()
par = dr.merge(re, on="primaryid")
k = ["drugname_norm", "pt_norm"]
sa = T(A, "oro/senales_prr_ror"); sd = T(D, "oro/senales_prr_ror")
N0 = float((sd["a"] + sd["b"] + sd["c"] + sd["d"]).mode().iloc[0]) - 0.5
# B = despues + reaparecidos (solo se pueden añadir a combinaciones que ya esten en 'despues' o en 'antes')
cab = par.groupby(k)["primaryid"].nunique().rename("r_a"); cd = par.groupby("drugname_norm")["primaryid"].nunique().rename("r_nf"); cr = par.groupby("pt_norm")["primaryid"].nunique().rename("r_nr")
NR = par["primaryid"].nunique()
# base: antes (a,nf,nr) menos eliminados NO reaparecidos = despues + reaparecidos
x = sa[k].copy(); x["a0"] = sa["a"] - .5; x["nf"] = sa["a"] + sa["b"] - 1; x["nr"] = sa["a"] + sa["c"] - 1
y = sd[k].copy(); y["a0d"] = sd["a"] - .5; y["nfd"] = sd["a"] + sd["b"] - 1; y["nrd"] = sd["a"] + sd["c"] - 1
m = sd.merge(cab.reset_index(), on=k, how="left").merge(cd.reset_index(), on="drugname_norm", how="left").merge(cr.reset_index(), on="pt_norm", how="left").fillna({"r_a": 0, "r_nf": 0, "r_nr": 0})
UM, MC, UC = config.SENAL_PRR_MIN, config.SENAL_CASOS_MIN, config.SENAL_CHI2_MIN
def calc(a0, nf, nr, N):
    a = a0 + .5; b = nf - a0 + .5; c = nr - a0 + .5; d = N - a - b - c + .5
    prr = (a / (a + b)) / (c / (c + d)); chi2 = N * (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))
    return prr, chi2, (prr >= UM) & (a >= MC) & (chi2 >= UC)
m["a0"] = m["a"] - .5; m["nf"] = m["a"] + m["b"] - 1; m["nr"] = m["a"] + m["c"] - 1
pB, cB, eB = calc(m["a0"] + m["r_a"], m["nf"] + m["r_nf"], m["nr"] + m["r_nr"], N0 + NR)
m["prrB"], m["chi2B"], m["esB"] = pB, cB, eB
ch = m[m["esB"] != m["es_senal"].astype(bool)].copy()
ch["a_real_despues"] = ch["a"] - .5; ch["a_real_B"] = ch["a0"] + ch["r_a"]
ch["toca_reaparecido"] = (ch["r_a"] > 0) | (ch["r_nf"] > 0) | (ch["r_nr"] > 0)
ch["solo_N"] = ~ch["toca_reaparecido"]
ch["margen_prr"] = ch["prr"] - 2; ch["margen_chi2"] = ch["chi2"] - 4
out = {"N_despues": N0, "N_reaparecidos_en_base": int(NR), "pares": len(par), "cambian_es_senal_B_vs_despues": len(ch),
       "de_ellos_solo_por_N": int(ch["solo_N"].sum()), "de_ellos_con_a_real_B_ge_20": int((ch["a_real_B"] >= 20).sum()),
       "T_a_F_al_pasar_a_B": int((~ch["esB"]).sum()), "F_a_T_al_pasar_a_B": int(ch["esB"].sum()),
       "detalle_a_ge_20": ch[ch["a_real_B"] >= 20][k + ["a_real_despues", "a_real_B", "r_a", "r_nf", "r_nr", "prr", "prrB", "chi2", "chi2B", "es_senal", "esB"]].to_dict("records"),
       "detalle_todos": ch[k + ["a_real_despues", "a_real_B", "prr", "prrB", "chi2", "chi2B", "es_senal", "esB"]].to_dict("records")}
# combinaciones que solo B tendria (a=3 al sumar reaparecidos)
ya = set(map(tuple, sd[k].values)); 
cand = [(kk, v) for kk, v in cab.items() if kk not in ya]
out["combinaciones_que_entrarian_en_B_por_a"] = len(cand)
# edad: 121 con age y age_cod pero age_years nula
dd = T(D, "plata/demo_curado", ["age", "age_cod", "age_years"])
w = dd[dd["age_years"].isna() & dd["age"].notna() & dd["age_cod"].notna()]
out["age_years_nula_con_age_y_cod"] = {"n": len(w), "por_age_cod": w["age_cod"].value_counts().to_dict(),
                                      "age_no_numerica": int(pd.to_numeric(w["age"], errors="coerce").isna().sum()),
                                      "age_max": float(pd.to_numeric(w["age"], errors="coerce").max()),
                                      "ejemplos": w.head(5).values.tolist()}
Path(sys.argv[3]).write_text(json.dumps(out, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k_: v for k_, v in out.items() if k_ not in ("detalle_todos",)}, default=str, ensure_ascii=False)[:3500])
