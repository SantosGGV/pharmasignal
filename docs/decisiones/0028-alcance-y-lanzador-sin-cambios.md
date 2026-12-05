# 0028 · Alcance de la prueba de referencia y ejecución con el lanzador sin cambios

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md)

## Contexto
El pipeline tiene muchos scripts y la muestra tiene 2 trimestres y 1.030 reportes con pares. Hay que fijar qué se ejecuta y con qué se lanza.

## Opciones
Alcance:
- A. Ingesta, los 8 scripts de curación en orden y `prr_ror.py`. Lo demás va en `[[referencia.fuera]]` con su motivo. **Elegida.**
- B. Incluir los scripts con umbrales altos. La muestra no los alcanza: por ejemplo, `analisis_geografico.py` pide 5.000 reportes por país.

Cómo lanzar:
- Con `lanzador.main(fases=…)`, sin cambiar el lanzador. **Elegida.**
- Cambiar el lanzador para la prueba. Descartada.

## Decisión
La prueba de extremo a extremo llama a `lanzador.main` con las fases de `config.LANZADOR_FASES` y una base temporal. El alcance es el de la opción A.

## Consecuencias
- Los scripts fuera no tienen prueba de referencia. Sus umbrales y su código propio no los ve la prueba.
- Antes de tocar un script que queda fuera, la tarea lo mete en la referencia con su comportamiento actual (regla de `docs/criterio.md`, dictamen 7.2). Por ejemplo, la 1.6 con `analisis_geografico.py`.
