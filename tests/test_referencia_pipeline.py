"""
Alcance de la prueba de referencia (0.5): qué scripts del lanzador se ejecutan
sobre la muestra y cuáles quedan fuera, con su motivo. Es rápida y no usa Spark.
"""

import os

from src import config

FASES = {f["nombre"]: f for f in config.LANZADOR_FASES}
SCRIPTS_FASES = {s for f in config.LANZADOR_FASES for s in f["scripts"]}


def _plan():
    """Scripts que ejecutaría la prueba, por fase y en el orden del lanzador."""
    fuera = {f["script"] for f in config.REFERENCIA_FUERA}
    plan = {}
    for f in config.LANZADOR_FASES:
        scripts = [os.path.basename(s) for s in f["scripts"] if s not in fuera]
        if scripts:
            plan[f["nombre"]] = scripts
    return plan


def test_cada_script_de_fuera_existe_y_pertenece_a_una_fase():
    assert config.REFERENCIA_FUERA
    for f in config.REFERENCIA_FUERA:
        assert os.path.isfile(f["script"]), f["script"]
        assert f["script"] in SCRIPTS_FASES, f["script"]
        assert f["motivo"].strip()


def test_no_hay_scripts_repetidos_en_fuera():
    scripts = [f["script"] for f in config.REFERENCIA_FUERA]
    assert len(scripts) == len(set(scripts))


def test_validacion_y_control_son_fases_aparte():
    assert FASES["validacion"]["scripts"] == [str(config.RAIZ_REPO / "src/curacion/validar_curacion.py")]
    assert FASES["control"]["scripts"] == [str(config.RAIZ_REPO / "src/analisis/validar_senales.py")]


def test_el_plan_que_queda():
    assert _plan() == {
        "ingesta": ["ingesta_faers.py"],
        "curacion": [
            "curar_demo.py", "curar_drug.py", "curar_reac.py", "curar_outc.py",
            "curar_indi.py", "curar_ther.py", "curar_rpsr.py", "curar_geografia.py",
        ],
        "analisis": ["prr_ror.py"],
    }


def test_valores_de_la_seccion_referencia():
    assert config.REFERENCIA_MUESTRA == str(config.RAIZ_REPO / "tests/referencia/muestra")
    assert config.REFERENCIA_MEMORIA_MIN_GB == 18
    assert config.REFERENCIA_RTOL == 1e-9
