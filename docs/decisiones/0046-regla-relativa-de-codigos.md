# 0046 · Regla relativa: mediana de 4 trimestres, razón suavizada, suelo y `codigo_cambio` genérico

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico (dictamen previo, §3 y §7) y arquitecto (plan)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Dictamen: [2026-12-06_0.6-dictamen-previo.md](../ciencia/2026-12-06_0.6-dictamen-previo.md)

## Contexto
El control tiene que comparar cada trimestre con su historia sin que salte la variación normal de FAERS, y sin ver ningún dato antes del preregistro.

## Opciones
- **A. Poisson o binomial negativa.** Descartada: con miles de notificaciones, todo resulta significativo.
- **B. Farrington et al. (1996).** Descartada: pide varios años de línea base y modelar la estacionalidad.
- **C. z con la desviación típica.** Descartada: no es robusta con k = 4.
- **D. CUSUM o EWMA.** Descartada: están pensadas para derivas pequeñas y persistentes; aquí el objetivo son saltos bruscos.
- **E. Mediana de 4 trimestres anteriores, con razón suavizada (n+1)/(m+1), suelo y factor.** **Elegida** (Stroup et al., 1989).

## Decisión
- **Historia.** Mediana de los 4 trimestres anteriores presentes (`statistics.median`). Con 4 valores, la media de los dos centrales (C2b). Sin 4 anteriores, «sin historial».
- **Razón.** (n+1)/(m+1). Salta si es estrictamente mayor que g o menor que 1/g.
- **Suelo.** Inclusivo: max(n, m) ≥ 100. Un código bajo el suelo no se evalúa como fallo.
- **Factor.** 3,0 para fallo y 2,0 para aviso (R2).
- **Códigos.** `codigo_cambio` es genérico por (tabla, columna) y se aplica a `demo.reporter_country` y a `drug.role_cod` (C5). Un código ausente vale 0, y el nulo y el texto vacío son categorías propias.

## Consecuencias
- La mediana absorbe un cambio persistente en 2 o 3 trimestres. Por eso hay que aceptar trimestres seguidos (por ejemplo, «COUNTRY NOT SPECIFIED» de 2022q4 a 2023q2).
- Límite de detección (T9): siete países del EEE quedan bajo el suelo y no dan hallazgo.
- `drug.role_cod` no dio ningún hallazgo (predicción de 0).
- La regla no se ha validado con datos no vistos. Eso es la 3.1 (2026q1 y 2026q2).
