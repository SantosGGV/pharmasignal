# 0024 · El sello de ejecución va en el userMetadata del commit de Delta, con una tabla de ejecuciones

- Fecha: 2026-11-09 · Tarea: 0.4 · Estado: aceptada

## Contexto
Cada cifra debe poder rastrearse hasta la ejecución que la escribió y hasta el código de esa ejecución. Para eso, cada tabla necesita un sello con los datos de la ejecución.

El sello tiene que cumplir tres cosas:
- Leerse sin Spark, con deltalake 1.6.2.
- Quedar en el mismo commit que los datos. Si quedara en otro sitio, podría desfasarse de la tabla.
- Viajar en el paquete de demo sin datos personales ni rutas.

## Opciones
- A) Columnas de sello en cada tabla. Descartada: cambia el esquema de 40 tablas, repite los mismos valores en cada fila y Santos no lo quiere.
- B) `userMetadata` del commit de Delta, más una tabla `data/ejecuciones`. Elegida.
- C) Propiedades de tabla (TBLPROPERTIES). Descartada por ahora: obliga a usar `CREATE OR REPLACE` en 16 escrituras, con riesgo de cambiar el esquema. Se deja para la tarea 3.8.
- D) Un `_sello.json` junto a cada tabla. Descartada: no es atómico. El sello puede quedar escrito sin los datos, o al revés.

## Decisión
Opción B, con estas reglas:

- El sello es un JSON con estos campos:
  - `version`.
  - `ejecucion`: AAAAMMDD-8 hex, sin hora. Por ejemplo, `20261125-3ac3d49e`.
  - `origen`: `lanzador` o `manual`.
  - `commit`, `sucio`, `fase`, `script`.
  - `trimestres`.
  - `entradas`: un mapa de ruta relativa a versión Delta.
- El sello vigente de una tabla es el del último commit que cambió datos. OPTIMIZE, VACUUM y operaciones parecidas no lo tapan. Una escritura posterior sin sello sí lo tapa, y la tabla pasa a «sin sello».
- Si el log de Delta ya no conserva ese commit, el sello se busca en `data/ejecuciones`. Esa tabla guarda, para cada ejecución, la tabla y la versión que escribió. Guarda también las ejecuciones que fallan o se interrumpen.
- Las lecturas se fijan con `versionAsOf`. Así, lo anotado en el sello es exactamente lo que se leyó.
- Trimestres:
  - En la ingesta, los de las carpetas leídas.
  - En el resto de tablas, la unión de los trimestres de sus entradas.
  - Son «trimestres de las entradas», no trimestres de la tabla. Por ejemplo, las tablas `geo_*` solo usan datos hasta 2025Q2.
- Los scripts de Spark que se lanzan sin el lanzador salen con código 2. Solo `traducir_terminos.py` sella como `manual`.
- `trad_terminos` queda sin sello hasta que se regenere. Es un diccionario, no una cifra, y puede sustituirse por la traducción oficial de MedDRA.
- Antes de pintar el sello, se valida de forma estricta: `fullmatch`, sin rutas absolutas ni «..». El sello viaja en el paquete público.
- Hora de los commits: el `commitInfo.timestamp` de Delta lleva la hora y viaja en el paquete de la demo. Se acepta porque GitHub ya publica la hora de cada commit de git. Lo decide Santos.

## Consecuencias
- Todo commit del proyecto lleva sello.
- La interfaz muestra «sin sello» cuando falta el sello de una tabla.
- Las tablas no cambian de esquema. Los scripts que escriben tablas exigen el lanzador.
- El paquete de demo pasa a `datos-demo-v3`.
- Hasta reconstruir, las tablas no tienen sello. La reconstrucción de la 0.4 está en la [bitácora del 25 de noviembre](../bitacora/2026-11-25_0.4-reconstruccion.md).
- `trad_terminos` sigue sin sello hasta que se regenere.
- La opción C queda para la tarea 3.8.
