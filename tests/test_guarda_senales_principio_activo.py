"""
test_guarda_senales_principio_activo.py

Guarda de la condición C6 del dictamen final de la tarea 1.1: ningún fichero
de src/app/ puede nombrar la tabla oro/senales_principio_activo (ni
senales_principio_activo a secas). La interfaz no debe leerla.

No usan red ni Spark.

Ejecución:  pytest tests/test_guarda_senales_principio_activo.py -q
"""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
APP = RAIZ / "src" / "app"

NOMBRE = "senales_principio_activo"


def ficheros_que_la_nombran(carpeta: Path) -> list[Path]:
    """Ficheros de texto de la carpeta (recursivo) que contienen el nombre."""
    malos = []
    for f in sorted(carpeta.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        try:
            texto = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if NOMBRE in texto:
            malos.append(f)
    return malos


def test_src_app_no_nombra_senales_principio_activo():
    assert APP.is_dir(), "no existe src/app/"
    malos = ficheros_que_la_nombran(APP)
    assert not malos, (
        "src/app/ no puede nombrar oro/senales_principio_activo (C6): "
        + ", ".join(str(m.relative_to(RAIZ)) for m in malos)
    )


def test_la_guarda_detecta_el_caso_malo(tmp_path):
    (tmp_path / "limpio.py").write_text("x = 1\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "malo.py").write_text(
        'T = "oro/senales_principio_activo"\n', encoding="utf-8")
    assert ficheros_que_la_nombran(tmp_path) == [sub / "malo.py"]


def test_la_guarda_detecta_el_nombre_sin_capa(tmp_path):
    (tmp_path / "otro.py").write_text(
        "tabla = 'senales_principio_activo'\n", encoding="utf-8")
    assert len(ficheros_que_la_nombran(tmp_path)) == 1
