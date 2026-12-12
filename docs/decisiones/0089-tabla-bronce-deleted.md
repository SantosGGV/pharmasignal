# 0089 · La lista de eliminados entra en una tabla de bronce `deleted`

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D3)

## Contexto

Para quitar los casos eliminados hay que leer los 24 ficheros de eliminados de raw. Sus nombres tienen cuatro formatos (`DELETE<AA>Q<n>.txt`, `<AA>Q<n>DeletedCases.txt`, `ADR<AA>Q<n>DeletedCases.txt` y `<AA>Q<n>DeletedCases.txt` en una carpeta llamada `DELETED` o `Deleted`).

## Opciones

- **Bronce.** La ingesta crea `data/bronce/deleted`, y la curación la lee como cualquier tabla de bronce.
- **Leer raw en `curar_demo.py`.** El parseo se hace dentro de la curación.

## Decisión

Se elige **bronce**. Columnas: `caseid` (cadena normalizada), `id_original` (texto sin normalizar, para auditar), `trimestre_lista`, `fichero`, `linea`, `formato` y `valido`.

Motivos:
- Regla de capas (ADR 0013): la curación lee solo Delta de la capa anterior.
- La lista queda con su versión Delta y se puede comparar tabla a tabla con `comparar_tablas.py`.
- Los `.txt` ya están cubiertos por la suma sha256 de `integridad_faers.sha256`.

La alternativa de leer raw rompe la regla de capas, no deja versión Delta y mezcla un parseo que depende de cuatro formatos de nombre.

## Consecuencias

- Una fase de lectura pequeña (125.781 líneas) y una tabla más en el catálogo.
- Pendiente: el dictamen dice que la hoja privada del proyecto debe confirmar que crear esta tabla no amplía la 1.0. Esa lectura no la pudo hacer la sesión del científico. Si la hoja dijera otra cosa, manda la hoja.
