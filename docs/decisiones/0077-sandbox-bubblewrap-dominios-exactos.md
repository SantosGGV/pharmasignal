# 0077 · Sandbox de bubblewrap con dominios exactos

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: arquitecto (plan) y sesión principal

## Contexto
El bucle autónomo ejecuta órdenes sin pedir permiso en cada una. Necesita aislamiento de red y de ficheros. Hace falta instalar paquetes y consultar documentación, sin dejar salir datos a sitios no previstos.

## Opciones
1. Sin sandbox, confiando en las reglas. Es lo más simple, pero una orden mal escrita puede salir del repo.
2. **Sandbox de bubblewrap con dominios exactos.** Solo se permiten los dominios de una lista fija.

## Decisión
Se elige la opción 2. Dominios permitidos:
- Los de la regla 7 de CLAUDE.md.
- `pypi.org` y `files.pythonhosted.org`: para instalar desde los bloqueos.
- `repo1.maven.org`: para los jars de Spark.
- `dominios_consulta`: documentación y bibliografía, solo con `WebFetch`.

Estos dominios amplían la lista de fuentes de la regla 7 de CLAUDE.md. Lo hacen porque sin ellos no se pueden instalar las dependencias ni consultar la documentación.

Riesgo aceptado: `doi.org` redirige a otros dominios. Se acepta porque es solo lectura.

## Consecuencias
- Pendiente: instalar `bubblewrap` y `socat` (`sudo apt-get install -y bubblewrap socat`). Sin ellos el sandbox real no se mide.
