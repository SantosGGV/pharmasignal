# Equivalencias de RxNorm (tarea 1.1)

Diccionario que asocia la huella de un nombre de fármaco con su principio activo
de RxNorm (nivel IN). Lo escribe y lo valida `src/ingesta/fuentes/equivalencias.py`.

## Atribución

This product uses publicly available data courtesy of the U.S. National Library of Medicine (NLM), National Institutes of Health, Department of Health and Human Services; NLM is not responsible for the product and does not endorse or recommend this or any other product.

## Aviso

Estos datos pueden no reflejar la última versión de RxNorm. La versión usada y la
fecha de la descarga constan en `meta.json`.

## Ficheros

- `equivalencias_<0-f>.tsv`: columnas `huella`, `campo`, `rxcui_pa` y `metodo`. El
  fichero lo decide el primer carácter de la huella.
- `unidades.tsv`: columnas `rxcui_pa` y `unidad` (los IN, ordenados y unidos por « / »).
- `meta.json`: versión de RxNorm, fecha, largo de la huella y sha256 de cada fichero.

No se versionan los nombres de los fármacos, solo su huella.

## Cómo verificar una huella

La huella de una clave es el sha256 de su texto en UTF-8, con los primeros 16
caracteres hexadecimales (`rxnorm.huella_hex` en `config.toml`):

    python -c "import hashlib; print(hashlib.sha256('clave'.encode('utf-8')).hexdigest()[:16])"

Para comprobar la integridad de todo el diccionario (sumas de `meta.json` y
formato de cada fila):

    python -c "import sys; sys.path.insert(0, 'src'); from ingesta.fuentes import equivalencias as e; print(e.verificar('data/diccionarios/rxnorm'))"

Los ficheros se regeneran con `equivalencias.escribir`, no a mano.
