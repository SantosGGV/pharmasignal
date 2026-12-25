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

## Cómo se resuelve un nombre (`rxnav.py` y `rxnorm.py`)

Cascada cerrada del dictamen previo de la 1.1 (D3), sin coincidencia aproximada:
`prod_ai` exacto, `drugname_norm` exacto y `drugname_norm` sin las 26 palabras de
forma de `[rxnorm] palabras_forma`. Una combinación se toma todo o nada y se
identifica con su MIN. Un nombre con más de un principio activo queda ambiguo y
sin mapear. El campo `metodo` de cada fila es `prod_ai`, `nombre` o
`nombre_sin_forma`, con el sufijo `_norm` si solo lo encontró la búsqueda
normalizada de cadena.

Un término PIN de RxNorm (ingrediente con sal o éster, como «metformin hydrochloride»)
se resuelve a su IN por las relaciones de RxNorm sin mirar los MIN que tenga
relacionados: son las combinaciones en que aparece su ingrediente, no son del nombre
(dictamen final de la 1.1, 4.1 y C2). Con más de un IN es ambiguo. El control de MIN
(más de un MIN, o un MIN con otros ingredientes, es ambiguo) se queda para los términos
de producto (marcas, SCD, SBD y envases). Se regeneró el 25/12/2026 con la caché de
RxNorm 07-Dec-2026: 851 claves que eran ambiguas pasan a tener principio activo y
ninguna otra cambia.

### Semántica de `search` en `findRxcuiByString`

El cliente solo admite `search=0` (coincidencia exacta) y `search=1` (coincidencia
normalizada de cadena: mayúsculas, orden de palabras y puntuación). `search=2`
(mejor coincidencia, que cae a la aproximada) y `approximateTerm` están prohibidos
por el dictamen y el cliente los rechaza antes de llegar a la red.

Fuente: documentación oficial de RxNav, página `findRxcuiByString` (en el dominio
lhncbc.nlm.nih.gov, ruta `/RxNav/APIs/api-RxNorm.findRxcuiByString.html`).
**Pendiente de verificar con cita literal:** en esta sesión el acceso a ese
dominio lo bloqueó la lista de dominios del modo autónomo (`rxnav.nlm.nih.gov`
solo redirige a él), así que la descripción de arriba es la que se conoce de la
documentación, no una cita comprobada hoy. Hasta verificarla, la muestra de
precisión (H2) juzga por separado los emparejamientos que solo salen por
`search=1` (`metodo` con sufijo `_norm`).

### Contrato de las respuestas

`rxnav.CONTRATO` describe las cuatro respuestas que se usan (`version.json`,
`rxcui.json`, `rxcui/<id>/properties.json` y `rxcui/<id>/related.json`). Cada una
se valida antes de usarse; una respuesta fuera de contrato detiene la descarga.
Solo se aceptan conceptos vigentes (`suppress` = `N`); los obsoletos o suprimidos
quedan sin mapear. Cada respuesta se guarda en la caché local con su URL, fecha,
sha256 y versión de RxNorm (`manifiesto.jsonl`).
