"""Textos del aviso de sesgo fuera de EE. UU. (1.12, dictamen final 10.1 a 10.3)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src" / "app"))
import textos_geografico as tg  # noqa: E402

from src import config  # noqa: E402


def test_aviso_sin_cifras_y_con_senal_no_causalidad():
    for es in (True, False):
        txt = tg.aviso_fuera_eeuu(es)
        assert not any(c.isdigit() for c in txt)
    assert "Una señal no es una prueba de causalidad." in tg.aviso_fuera_eeuu(True)
    assert "A signal is not proof of causation." in tg.aviso_fuera_eeuu(False)
    assert "Fuera de EE. UU." in tg.aviso_fuera_eeuu(True)


def test_pie_mapa_usa_el_minimo_de_config():
    m = config.GEOGRAFIA_MIN_REPORTES_PAIS
    assert f"{m:,}".replace(",", ".") in tg.pie_mapa_gravedad(True, m)
    assert f"{m:,}" in tg.pie_mapa_gravedad(False, m)
    assert "5.000" not in tg.pie_mapa_gravedad(True, 123)
    assert "123" in tg.pie_mapa_gravedad(False, 123)


def test_textos_viejos_retirados():
    fuente = (RAIZ / "src/app/streamlit_app.py").read_text(encoding="utf-8")
    assert "principalmente lo grave" not in fuente
    assert "mainly severe cases" not in fuente
    assert fuente.count("tg.aviso_fuera_eeuu") == 2


def test_eje_y_nota_peso_espana():
    assert tg.eje_peso_espana(True) == "% de los casos con país identificable"
    assert tg.eje_peso_espana(False) == "% of cases with an identifiable country"
    assert "Entre 2020 y 2022" in tg.nota_peso_espana(True)
    assert "Between 2020 and 2022" in tg.nota_peso_espana(False)
