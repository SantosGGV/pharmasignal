"""Medición del impacto de la 1.0 sobre datos reales (sin Spark, con el candado).

    python scripts/ciencia/medir_1_0.py <data_antes> <data_despues> <salida.json>

Se lanza a mano, nunca desde el lanzador: coge el candado del pipeline (no
corre a la vez que Spark) y solo lee. «Después» debe ser una base aparte
(PHARMASIGNAL_BASE), nunca la del repositorio. Las rutas van por argumento y
el repositorio se deduce de la ubicación del script.

Antes = base con el código de 873ef30 (data/). Después = base aparte con la 1.0.
Mide H1-H7 y A1-A5 del dictamen previo, HR, eliminados en curadas e hijas, y
predice senales_prr_ror «después» restando de «antes» las contribuciones de los
casos eliminados (comprobación independiente del resultado de Spark).
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable

REPO = str(Path(__file__).resolve().parents[2])
sys.path.insert(0, REPO)
sys.path.insert(0, REPO + "/scripts")
from src import lanzador, config  # noqa: E402
import comparar_tablas as ct  # noqa: E402

ANTES = Path(sys.argv[1])
DESPUES = Path(sys.argv[2])
SALIDA = Path(sys.argv[3])
res = {}
T0 = time.time()


def log(m):
    print(f"[{time.time() - T0:7.0f}s] {m}", flush=True)


def ds(base, rel):
    return DeltaTable(str(base / rel)).to_pyarrow_dataset()


def tabla(base, rel, columnas=None):
    return ds(base, rel).to_table(columns=columnas)


fd, quien = lanzador.coger_candado(config.LANZADOR_CANDADO)
if fd is None:
    print("candado ocupado", quien)
    sys.exit(75)
lanzador.anotar_candado(fd, f"pid={os.getpid()} medir_1_0")

res["versiones"] = {
    "antes": {t: DeltaTable(str(ANTES / t)).version() for t in
              ["bronce/demo", "plata/demo_curado", "plata/drug_curado", "plata/reac_curado", "oro/senales_prr_ror"]},
    "despues": {t: DeltaTable(str(DESPUES / t)).version() for t in
                ["bronce/demo", "bronce/deleted", "plata/demo_curado", "plata/drug_curado", "plata/reac_curado",
                 "oro/senales_prr_ror"]},
}

# ------------------------------------------------------------------ listas y bronce
dl = tabla(DESPUES, "bronce/deleted").to_pandas()
res["listas"] = {"lineas": len(dl), "validas": int(dl["valido"].sum()), "ids_unicos": int(dl["caseid"].nunique()),
                 "lineas_7_cifras": int((dl["caseid"].str.len() == 7).sum()),
                 "ids_7_cifras_unicos": int(dl.loc[dl["caseid"].str.len() == 7, "caseid"].nunique()),
                 "lineas_mas_de_9_cifras": int((dl["caseid"].str.len() > 9).sum()),
                 "lineas_con_tabulador": int(dl["id_original"].str.contains("\t").sum()),
                 "ficheros": int(dl["fichero"].nunique())}
L = set(dl.loc[dl["valido"], "caseid"])
bd = tabla(DESPUES, "bronce/demo", ["primaryid", "caseid", "caseversion", "trimestre"]).to_pandas()
res["bronce_demo"] = {"filas": len(bd), "caseid_unicos": int(bd["caseid"].nunique())}
en_demo = set(bd["caseid"]) & L
res["H1_esperado"] = {"ids_lista_con_demo_en_bronce": len(en_demo), "ids_lista_sin_demo": len(L) - len(en_demo)}
t7 = set(dl.loc[dl["caseid"].str.len() == 7, "caseid"])
t7tab = set(dl.loc[dl["id_original"].str.contains("\t"), "caseid"])
res["H1_esperado"]["ids_7_cifras_con_demo"] = len(t7 & en_demo)
res["H1_esperado"]["ids_con_tabulador_con_demo"] = len(t7tab & en_demo)
res["H1_esperado"]["ids_con_tabulador_unicos"] = len(t7tab)
# reaparecidos: DEMO en trimestre posterior a la primera lista / a la última lista
primera = dl[dl["valido"]].groupby("caseid")["trimestre_lista"].min()
ultima = dl[dl["valido"]].groupby("caseid")["trimestre_lista"].max()
dmax = bd[bd["caseid"].isin(en_demo)].groupby("caseid")["trimestre"].max()
dmin = bd[bd["caseid"].isin(en_demo)].groupby("caseid")["trimestre"].min()
reap = sorted(c for c in en_demo if dmax[c] > primera[c])
reap_ult = sorted(c for c in en_demo if dmax[c] > ultima[c])
res["reaparecidos"] = {"posterior_a_primera_lista": len(reap), "posterior_a_ultima_lista": len(reap_ult),
                       "todo_demo_posterior_a_primera_lista": int(sum(dmin[c] > primera[c] for c in reap))}
log("listas ok")

# ------------------------------------------------------------------ demo_curado (A1, A2, HR)
rel = "plata/demo_curado"
ta = tabla(ANTES, rel)
td = tabla(DESPUES, rel)
ca = ta["caseid"].combine_chunks()
cd = td["caseid"].combine_chunks()
r = {"filas_antes": len(ca), "filas_despues": len(cd),
     "caseid_unicos_antes": len(pc.unique(ca)), "caseid_unicos_despues": len(pc.unique(cd))}
set_a, set_d = set(ca.to_pylist()), set(cd.to_pylist())
quitados = set_a - set_d
r["caseid_solo_antes"] = len(quitados)
r["caseid_solo_despues"] = len(set_d - set_a)
r["H1_quitados_igual_a_esperado"] = quitados == en_demo
r["H1_esperado_menos_quitados"] = len(en_demo - quitados)
r["H1_quitados_menos_esperado"] = len(quitados - en_demo)
r["casos_tras_eliminar"] = len(set_d)
r["caseid_de_lista_en_despues"] = len(set_d & L)
# esquema
r["esquema_igual"] = ta.schema.names == td.schema.names
# supervivientes: alinear por caseid
ia = pc.sort_indices(ca)
idd = pc.sort_indices(cd)
mask_a = pc.is_in(ca, value_set=cd)
mask_d = pc.is_in(cd, value_set=ca)
ia = pc.filter(ia, pc.take(mask_a, ia))
idd = pc.filter(idd, pc.take(mask_d, idd))
assert len(ia) == len(idd)
claves = pc.take(ca, ia)
assert pc.all(pc.equal(claves, pc.take(cd, idd))).as_py()
caseids = np.asarray(claves.to_numpy(zero_copy_only=False), dtype=object)
emp = ct.empates(DESPUES / "bronce/demo")
empates_c = set(emp["caseid"])
r["empates_total_bronce"] = len(empates_c)
r["empates_que_son_eliminados"] = len(empates_c & L)
r["empates_supervivientes"] = len(empates_c - L)
cambia = {}
dist = np.zeros(len(ia), dtype=bool)
mask_edad = np.zeros(len(ia), dtype=bool)
age_cod = None
xa = ya = None
for c in ta.schema.names:
    x = pc.take(ta[c].combine_chunks(), ia)
    y = pc.take(td[c].combine_chunks(), idd)
    if c == "age_years":
        xa = np.asarray(x.to_numpy(zero_copy_only=False), dtype=float)
        ya = np.asarray(y.to_numpy(zero_copy_only=False), dtype=float)
        mask_edad = ~((xa == ya) | (np.isnan(xa) & np.isnan(ya)))
        cambia[c] = int(mask_edad.sum())
        continue
    ne = pc.fill_null(pc.not_equal(x, y), False)
    nul = pc.not_equal(pc.is_null(x), pc.is_null(y))
    d = np.asarray(pc.or_(ne, nul).to_numpy(zero_copy_only=False), dtype=bool)
    cambia[c] = int(d.sum())
    dist |= d
    if c == "age_cod":
        age_cod = np.asarray(x.to_numpy(zero_copy_only=False), dtype=object)
r["columnas_que_cambian_en_supervivientes"] = {k: v for k, v in cambia.items() if v}
cas_dif = set(caseids[dist])
r["A2_casos_con_cambio_fuera_de_edad"] = len(cas_dif)
r["A2_de_ellos_en_empates"] = len(cas_dif & empates_c)
r["A2_de_ellos_fuera_de_empates"] = len(cas_dif - empates_c)
r["A2_ejemplos_fuera_de_empates"] = sorted(cas_dif - empates_c)[:5]
r["A2_empates_supervivientes_sin_cambio_visible"] = len((empates_c - L) - cas_dif)
cas_edad = set(caseids[mask_edad])
r["A2_age_years_cambia"] = len(cas_edad)
r["A2_age_years_cambia_por_age_cod_antes"] = pd.Series(age_cod[mask_edad]).fillna("(nulo)").value_counts().to_dict()
r["A2_age_years_cambia_y_en_empate"] = len(cas_edad & empates_c)
# la edad de los que cambian: antes nula y después no nula
r["A2_age_years_antes_nula_despues_no"] = int((np.isnan(xa[mask_edad]) & ~np.isnan(ya[mask_edad])).sum())
r["A2_age_years_otro_cambio"] = int((~(np.isnan(xa[mask_edad]) & ~np.isnan(ya[mask_edad]))).sum())
r["A2_ejemplos_age_years"] = [[None if np.isnan(xa[i]) else float(xa[i]), None if np.isnan(ya[i]) else float(ya[i]),
                               str(age_cod[i])] for i in np.flatnonzero(mask_edad)[:5]]
# HR
ac_a = np.asarray(pc.fill_null(ta["age_cod"], "(nulo)").to_numpy(zero_copy_only=False), dtype=object)
ac_d = np.asarray(pc.fill_null(td["age_cod"], "(nulo)").to_numpy(zero_copy_only=False), dtype=object)
ay_a = np.asarray(ta["age_years"].to_numpy(zero_copy_only=False), dtype=float)
ay_d = np.asarray(td["age_years"].to_numpy(zero_copy_only=False), dtype=float)
hr_a, hr_d = ac_a == "HR", ac_d == "HR"
c_a_hr = np.asarray(ca.to_numpy(zero_copy_only=False), dtype=object)[hr_a]
elim_hr = int(sum(c in L for c in c_a_hr))
r["HR"] = {"casos_antes": int(hr_a.sum()), "con_edad_nula_antes": int((hr_a & np.isnan(ay_a)).sum()),
           "de_ellos_eliminados": elim_hr, "casos_despues": int(hr_d.sum()),
           "con_edad_nula_despues": int((hr_d & np.isnan(ay_d)).sum()),
           "con_edad_despues": int((hr_d & ~np.isnan(ay_d)).sum()),
           "edad_min_despues": float(np.nanmin(ay_d[hr_d])) if hr_d.any() else None,
           "edad_max_despues": float(np.nanmax(ay_d[hr_d])) if hr_d.any() else None,
           "edad_nula_pero_age_informada_despues": int((hr_d & np.isnan(ay_d) & ~np.asarray(
               pc.is_null(td["age"]).to_numpy(zero_copy_only=False))).sum())}
age_d = np.asarray(td["age"].to_numpy(zero_copy_only=False), dtype=object)
r["age_cod_nulo_con_age_informada_despues"] = int(((ac_d == "(nulo)") & pd.notna(age_d)).sum())
r["age_years_nula_con_age_y_age_cod_despues"] = int((np.isnan(ay_d) & pd.notna(age_d) & (ac_d != "(nulo)")).sum())
r["age_years_fuera_0_120_despues"] = int(((ay_d < 0) | (ay_d > 120)).sum())
res["demo_curado"] = r
# demo_geo: sin eliminados
dg = tabla(DESPUES, "plata/demo_geo", ["caseid", "primaryid"])
res["demo_geo"] = {"filas_despues": dg.num_rows,
                   "caseid_de_lista": int(pc.sum(pc.is_in(dg["caseid"], value_set=pa.array(sorted(L)))).as_py() or 0),
                   "misma_primaryid_que_demo_curado": bool(set(dg["primaryid"].to_pylist()) == set(td["primaryid"].to_pylist()))}
log("demo_curado ok")
prim_d = td["primaryid"].combine_chunks()
prim_a = ta["primaryid"].combine_chunks()
h_d = ct._hash_columna(prim_d, "primaryid")[0]
h_a = ct._hash_columna(prim_a, "primaryid")[0]
PE_mask = pd.Series(ca.to_numpy(zero_copy_only=False)).isin(L).to_numpy()
PE = set(np.asarray(prim_a.to_numpy(zero_copy_only=False), dtype=object)[PE_mask])  # primaryid de eliminados (antes)
res["demo_curado"]["primaryid_eliminados_antes"] = len(PE)
hPE = ct._hash_columna(pa.array(sorted(PE), pa.string()), "primaryid")[0]
del ta, td

# ------------------------------------------------------------------ hijas (A3)
res["hijas"] = {}
pares_pid = {}
for t in ["drug_curado", "reac_curado", "outc_curado", "indi_curado", "ther_curado", "rpsr_curado"]:
    rel = f"plata/{t}"
    da, dd = ds(ANTES, rel), ds(DESPUES, rel)
    cols = sorted(da.schema.names)
    rr = {"esquema_igual": cols == sorted(dd.schema.names)}

    def recorrer(d, cols):
        k, h, cl = [], [], []
        for lote in d.to_batches(batch_size=1_000_000):
            k.append(ct._hash_columna(lote.column("primaryid"), "primaryid")[0])
            h.append(ct._hash_filas(lote, cols))
            cl.append(np.asarray(pc.is_in(lote.column("caseid"), value_set=pa.array(sorted(L))).to_numpy(
                zero_copy_only=False), dtype=bool))
        return np.concatenate(k), np.concatenate(h), np.concatenate(cl)

    ka, ha, cla = recorrer(da, cols)
    kd, hd, cld = recorrer(dd, cols)
    rr["filas_antes"], rr["filas_despues"] = len(ka), len(kd)
    rr["filas_antes_con_caseid_de_lista"] = int(cla.sum())
    rr["filas_despues_con_caseid_de_lista"] = int(cld.sum())
    en_pe_a = np.isin(ka, hPE)
    rr["filas_antes_de_primaryid_eliminados"] = int(en_pe_a.sum())
    en_demo_a = np.isin(ka, h_a)
    rr["filas_antes_huerfanas"] = int((~en_demo_a).sum())
    rr["filas_despues_huerfanas"] = int((~np.isin(kd, h_d)).sum())
    surv_a = np.isin(ka, h_d)
    rr["filas_antes_de_primaryid_supervivientes"] = int(surv_a.sum())
    with np.errstate(over="ignore"):
        s_a = np.uint64(ha[surv_a].sum(dtype=np.uint64))
        s_d = np.uint64(hd.sum(dtype=np.uint64))
    rr["A3_filas_supervivientes_identicas"] = bool(surv_a.sum() == len(kd) and s_a == s_d)
    rr["filas_quitadas"] = len(ka) - len(kd)
    rr["quitadas_igual_a_primaryid_eliminados"] = (len(ka) - len(kd)) == int(en_pe_a.sum()) - 0
    res["hijas"][t] = rr
    if t in ("drug_curado", "reac_curado"):
        pares_pid[t] = (ka, kd)
    log(f"hija {t} ok")
    del ha, hd, cla, cld

# ------------------------------------------------------------------ N e independiente: pares de PE
def tabla_pares(base, hijas_pid_set=None):
    """(primaryid, drugname_norm, pt_norm) distintos de los primaryid pedidos, desde las hijas de esa base."""
    d = ds(base, "plata/drug_curado")
    f = (pc.field("rol") == "PS")
    if hijas_pid_set is not None:
        f = f & pc.field("primaryid").isin(sorted(hijas_pid_set))
    dr = d.to_table(columns=["primaryid", "drugname_norm"], filter=f).to_pandas().drop_duplicates()
    rc = ds(base, "plata/reac_curado")
    f2 = pc.field("primaryid").isin(sorted(hijas_pid_set)) if hijas_pid_set is not None else None
    re_ = rc.to_table(columns=["primaryid", "pt_norm"], filter=f2).to_pandas().drop_duplicates()
    return dr, re_


dr_e, re_e = tabla_pares(ANTES, PE)
par_e = dr_e.merge(re_e, on="primaryid", how="inner").drop_duplicates()
pid_en_base_e = par_e["primaryid"].nunique()
res["eliminados_en_base_analitica_antes"] = {"primaryid_eliminados": len(PE), "con_PS_y_reaccion": int(pid_en_base_e),
                                              "pares": len(par_e), "farmacos": int(par_e["drugname_norm"].nunique()),
                                              "reacciones": int(par_e["pt_norm"].nunique())}
log("pares de eliminados ok")


def n_base(base):
    """N = primaryid con PS y con reacción, distinto, desde las hijas de esa base."""
    d = ds(base, "plata/drug_curado").to_table(columns=["primaryid"], filter=pc.field("rol") == "PS")
    a = pc.unique(d["primaryid"])
    r_ = pc.unique(ds(base, "plata/reac_curado").to_table(columns=["primaryid"])["primaryid"])
    return len(pc.filter(a, pc.is_in(a, value_set=r_)))


N_a_calc, N_d_calc = n_base(ANTES), n_base(DESPUES)
log("N ok")

# ------------------------------------------------------------------ senales
sa = tabla(ANTES, "oro/senales_prr_ror").to_pandas()
sd = tabla(DESPUES, "oro/senales_prr_ror").to_pandas()
k = ["drugname_norm", "pt_norm"]
sumN = lambda s: float((s["a"] + s["b"] + s["c"] + s["d"]).mode().iloc[0]) - 0.5
N_a_tab, N_d_tab = sumN(sa), sumN(sd)
res["N"] = {"N_tabla_antes": N_a_tab, "N_tabla_despues": N_d_tab, "N_calculado_antes": N_a_calc,
            "N_calculado_despues": N_d_calc, "caida_tabla": N_a_tab - N_d_tab, "caida_esperada_A5": int(pid_en_base_e),
            "A5_igual": (N_a_tab - N_d_tab) == int(pid_en_base_e)}
UM, MC, UC = config.SENAL_PRR_MIN, config.SENAL_CASOS_MIN, config.SENAL_CHI2_MIN
IC = config.SENAL_ROR_IC_INF_UMBRAL


def recomputar(a0, nf, nr, N):
    a = a0 + 0.5
    b = (nf - a0) + 0.5
    c = (nr - a0) + 0.5
    d = N - a - b - c + 0.5
    prr = (a / (a + b)) / (c / (c + d))
    ror = (a * d) / (b * c)
    se = np.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    inf = np.exp(np.log(ror) - 1.96 * se)
    chi2 = (N * (a * d - b * c) * (a * d - b * c)) / ((a + b) * (c + d) * (a + c) * (b + d))
    es = (prr >= UM) & (a >= MC) & (chi2 >= UC)
    return pd.DataFrame({"a": a, "b": b, "c": c, "d": d, "prr": prr, "ror": ror, "chi2": chi2, "es_senal": es,
                         "ror_significativo": inf > IC})


base = sa[k].copy()
base["a0"] = sa["a"] - 0.5
base["nf"] = sa["a"] + sa["b"] - 1
base["nr"] = sa["a"] + sa["c"] - 1
chk = recomputar(base["a0"], base["nf"], base["nr"], N_a_tab)
res["reproduce_antes"] = {"es_senal_igual": int((chk["es_senal"].values == sa["es_senal"].values).sum()),
                          "filas": len(sa), "prr_rel_max": float(((chk["prr"] - sa["prr"]).abs() / sa["prr"]).max())}


def contribuciones(par):
    cab = par.groupby(k)["primaryid"].nunique().rename("e_a")
    cd_ = par.groupby("drugname_norm")["primaryid"].nunique().rename("e_nf")
    cr_ = par.groupby("pt_norm")["primaryid"].nunique().rename("e_nr")
    return cab, cd_, cr_


def predecir(par, N_quitados):
    cab, cd_, cr_ = contribuciones(par)
    p = base.merge(cab.reset_index(), on=k, how="left")
    p = p.merge(cd_.reset_index(), on="drugname_norm", how="left").merge(cr_.reset_index(), on="pt_norm", how="left")
    p[["e_a", "e_nf", "e_nr"]] = p[["e_a", "e_nf", "e_nr"]].fillna(0)
    p["a1"], p["nf1"], p["nr1"] = p["a0"] - p["e_a"], p["nf"] - p["e_nf"], p["nr"] - p["e_nr"]
    p = p[p["a1"] >= MC].reset_index(drop=True)
    out = recomputar(p["a1"], p["nf1"], p["nr1"], N_a_tab - N_quitados)
    out[k] = p[k].values
    return out


pred = predecir(par_e, int(pid_en_base_e))
m = pred.merge(sd, on=k, how="outer", suffixes=("_p", "_r"), indicator=True)
bo = m[m["_merge"] == "both"]
dif = {"filas_predichas": len(pred), "filas_reales": len(sd), "solo_prediccion": int((m["_merge"] == "left_only").sum()),
       "solo_real": int((m["_merge"] == "right_only").sum())}
for c in ["a", "b", "c", "d"]:
    dif[f"{c}_distinto"] = int((bo[f"{c}_p"] != bo[f"{c}_r"]).sum())
dif["es_senal_distinto"] = int((bo["es_senal_p"].astype(bool) != bo["es_senal_r"].astype(bool)).sum())
dif["ror_significativo_distinto"] = int((bo["ror_significativo_p"].astype(bool) != bo["ror_significativo_r"].astype(bool)).sum())
for c in ["prr", "ror", "chi2"]:
    rel = ((bo[f"{c}_p"] - bo[f"{c}_r"]).abs() / bo[f"{c}_r"].abs().replace(0, np.nan))
    dif[f"{c}_rel_max"] = float(rel.max())
res["prediccion_vs_real"] = dif
log("prediccion ok")

# comparacion antes vs despues (real)
M = sa.merge(sd, on=k, how="outer", suffixes=("_a", "_d"), indicator=True)
s = {"combinaciones_antes": len(sa), "combinaciones_despues": len(sd),
     "solo_antes": int((M["_merge"] == "left_only").sum()), "solo_despues": int((M["_merge"] == "right_only").sum()),
     "es_senal_antes": int(sa["es_senal"].sum()), "es_senal_despues": int(sd["es_senal"].sum()),
     "confirmadas_antes": int((sa["es_senal"] & sa["ror_significativo"]).sum()),
     "confirmadas_despues": int((sd["es_senal"] & sd["ror_significativo"]).sum()),
     "respaldo_antes": int((sa["es_senal"] & (sa["a"] - 0.5 >= 20)).sum()),
     "respaldo_despues": int((sd["es_senal"] & (sd["a"] - 0.5 >= 20)).sum())}
solo_a = M[M["_merge"] == "left_only"]
s["solo_antes_eran_senal"] = int(solo_a["es_senal_a"].fillna(False).astype(bool).sum())
b = M[M["_merge"] == "both"]
ea, ed = b["es_senal_a"].astype(bool), b["es_senal_d"].astype(bool)
tf, ft = ea & ~ed, ~ea & ed
s["comunes"] = len(b)
s["T_a_F_en_comunes"] = int(tf.sum())
s["F_a_T_en_comunes"] = int(ft.sum())
n_tf = int(tf.sum()) + s["solo_antes_eran_senal"]
n_cambios = n_tf + int(ft.sum())
s["H3_cambian_es_senal_total"] = n_cambios
s["H3_pct_sobre_combinaciones_antes"] = round(100 * n_cambios / len(sa), 4)
s["H3_pct_sobre_senales_antes"] = round(100 * n_cambios / sa["es_senal"].sum(), 4)
s["H3_pct_solo_comunes"] = round(100 * (tf.sum() + ft.sum()) / len(b), 4)
s["H4_dejan_de_serlo"] = n_tf
s["H4_pct_dejan_de_serlo"] = round(100 * n_tf / max(1, n_cambios), 2)
a_ch = pd.concat([b.loc[tf | ft, "a_a"], solo_a.loc[solo_a["es_senal_a"].fillna(False).astype(bool), "a_a"]]) - 0.5
s["H4_a_antes_de_los_que_cambian"] = {"min": float(a_ch.min()) if len(a_ch) else None,
                                      "mediana": float(a_ch.median()) if len(a_ch) else None,
                                      "max": float(a_ch.max()) if len(a_ch) else None,
                                      "entre_3_y_5": int(((a_ch >= 3) & (a_ch <= 5)).sum()),
                                      "n": int(len(a_ch)), "ge_20": int((a_ch >= 20).sum())}
for c in ["a", "b", "c", "d"]:
    s[f"{c}_cambia_en_comunes"] = int((b[f"{c}_a"] != b[f"{c}_d"]).sum())
# H5: combinaciones sin eliminados en a, a+b, a+c (por construccion: farmaco no afectado y reaccion no afectada)
afect_f = set(par_e["drugname_norm"])
afect_r = set(par_e["pt_norm"])
lim = b[~b["drugname_norm"].isin(afect_f) & ~b["pt_norm"].isin(afect_r)]
rel = ((lim["prr_d"] - lim["prr_a"]).abs() / lim["prr_a"].abs().replace(0, np.nan))
mism = ((lim["a_a"] != lim["a_d"]) | ((lim["a_a"] + lim["b_a"]) != (lim["a_d"] + lim["b_d"])) |
        ((lim["a_a"] + lim["c_a"]) != (lim["a_d"] + lim["c_d"])))
s["H5_A4_combinaciones_sin_eliminados"] = len(lim)
s["H5_A4_a_ab_ac_distintos"] = int(mism.sum())
s["H5_prr_rel_max"] = float(rel.max())
s["H5_prr_rel_mediana"] = float(rel.median())
s["H5_prr_rel_gt_0_5pct"] = int((rel > 0.005).sum())
s["H5_cambian_es_senal_entre_ellas"] = int((lim["es_senal_a"].astype(bool) != lim["es_senal_d"].astype(bool)).sum())
rel_todas = ((b["prr_d"] - b["prr_a"]).abs() / b["prr_a"].abs().replace(0, np.nan))
s["prr_rel_cambio_todas_las_comunes"] = {"max": float(rel_todas.max()), "p99": float(rel_todas.quantile(0.99)),
                                         "mediana": float(rel_todas.median()),
                                         "n_distintas_de_cero": int((rel_todas > 0).sum())}
ch = b[tf | ft]
res["senales_prr_ror"] = s
res["senales_prr_ror_ejemplos_cambian"] = ch[k + ["a_a", "a_d", "prr_a", "prr_d", "chi2_a", "chi2_d"]].head(8).to_dict("records")
log("senales ok")

# ------------------------------------------------------------------ H7: reaparecidos con la semantica B
reap_set = set(reap)
bd_r = bd[bd["caseid"].isin(reap_set)]
# primaryid de los reaparecidos en antes (el ganador de la deduplicacion de antes)
da_ = tabla(ANTES, "plata/demo_curado", ["primaryid", "caseid", "trimestre"]).to_pandas()
g = da_[da_["caseid"].isin(reap_set)]
gan_posterior = int(sum(tr > primera[c] for c, tr in zip(g["caseid"], g["trimestre"])))
PR = set(g["primaryid"])
par_r = par_e[par_e["primaryid"].isin(PR)]
res["H7"] = {"reaparecidos": len(reap_set), "ganador_antes_posterior_a_lista": gan_posterior,
             "reaparecidos_en_base_analitica": int(par_r["primaryid"].nunique()), "pares": len(par_r)}
par_B = par_e[~par_e["primaryid"].isin(PR)]
predB = predecir(par_B, int(par_B["primaryid"].nunique()))
mB = predB.merge(sd, on=k, how="outer", suffixes=("_B", "_r"), indicator=True)
bB = mB[mB["_merge"] == "both"]
res["H7"]["combinaciones_B"] = len(predB)
res["H7"]["solo_B"] = int((mB["_merge"] == "left_only").sum())
res["H7"]["solo_real"] = int((mB["_merge"] == "right_only").sum())
chg_both = bB[bB["es_senal_B"].astype(bool) != bB["es_senal_r"].astype(bool)]
chg_solo = mB[(mB["_merge"] == "left_only") & mB["es_senal_B"].astype(bool)]
res["H7"]["cambian_es_senal_en_comunes"] = len(chg_both)
res["H7"]["aparecerian_como_senal_solo_en_B"] = len(chg_solo)
aB = pd.concat([chg_both["a_B"], chg_solo["a_B"]]) - 0.5
res["H7"]["cambian_con_a_ge_20"] = int((aB >= 20).sum())
res["H7"]["cambian_a_max"] = float(aB.max()) if len(aB) else None
res["H7"]["ejemplos"] = chg_both[k + ["a_B", "a_r", "prr_B", "prr_r"]].head(5).to_dict("records")
log("H7 ok")

# ------------------------------------------------------------------ Espana
ga = tabla(ANTES, "oro/geo_senales_espana").to_pandas()
gd = tabla(DESPUES, "oro/geo_senales_espana").to_pandas()
g = ga.merge(gd, on=k, how="outer", suffixes=("_a", "_d"), indicator=True)
e = {"filas_antes": len(ga), "filas_despues": len(gd), "solo_antes": int((g["_merge"] == "left_only").sum()),
     "solo_despues": int((g["_merge"] == "right_only").sum())}
gb = g[g["_merge"] == "both"]
for nombre in ["es", "global"]:
    ea = gb[f"es_senal_{nombre}_a"].fillna(False).astype(bool)
    ed = gb[f"es_senal_{nombre}_d"].fillna(False).astype(bool)
    tf, ft = ea & ~ed, ~ea & ed
    sol_a = g[g["_merge"] == "left_only"][f"es_senal_{nombre}_a"].fillna(False).astype(bool).sum()
    e[nombre] = {"senales_antes": int(ga[f"es_senal_{nombre}"].fillna(False).sum()),
                 "senales_despues": int(gd[f"es_senal_{nombre}"].fillna(False).sum()),
                 "T_a_F_en_comunes": int(tf.sum()), "F_a_T_en_comunes": int(ft.sum()),
                 "senales_en_filas_solo_antes": int(sol_a),
                 "cambian_total": int(tf.sum() + ft.sum() + sol_a),
                 "pct_sobre_filas_antes": round(100 * (tf.sum() + ft.sum() + sol_a) / len(ga), 4)}
e["comunes"] = len(gb)
e["casos_es_cambia_en_comunes"] = int((gb["casos_es_a"] != gb["casos_es_d"]).sum())
e["casos_global_cambia_en_comunes"] = int((gb["casos_global_a"] != gb["casos_global_d"]).sum())
res["geo_senales_espana"] = e
log("espana ok")

SALIDA.write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
os.close(fd)
log("fin")
