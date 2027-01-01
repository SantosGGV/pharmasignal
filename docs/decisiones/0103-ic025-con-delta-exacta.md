# 0103 · IC025 con δ(a) exacta en vez de la ecuación 13

- Fecha: 2026-12-26 · Tarea: 1.4 · Estado: aceptada (decidida por el equipo), tomada por el arquitecto
- Número: nació como 0101 en la rama fase1/1.4-bcpnn; pasa a 0103 porque main ya usa 0101 y 0102.

## Contexto
La 1.4 calcula el IC y su límite inferior IC025 (método BCPNN, Norén 2013, con α = ½). La ecuación 13 aproxima el IC025. Su error llega a 0,0493 log2 en O = 16. La tolerancia de la 1.4 es 0,005.

## Opciones
- A) Usar la ecuación 13. Descartada: el error supera la tolerancia.
- B) IC025 = ic − δ(a), con δ(a) = log2(a + ½) − log2 G⁻¹(0,025; a + ½, 1). Se calcula en el driver para valores distintos de a y se une con broadcast. Sin scipy. La forma cerrada con erf sirve de oráculo, con error ≤ 1e-9. Es la opción elegida.

## Decisión
IC025 = ic − δ(a), con δ(a) calculada como en la opción B. `ic` e `ic025` se comparan con tolerancia absoluta de 1e-9. Se prohíbe volver a la ecuación 13 para el IC025.

## Consecuencias
- Hay que probar que el IC025 no vuelve a la ecuación 13. La mutación `ic025_aproximado` debe detectarse.
- El oráculo en forma cerrada necesita pruebas propias contra la forma cerrada.
- Sin dependencia nueva (sin scipy).
- Entrada de origen: [bitácora 1.4](../bitacora/2026-12-26_1.4-bcpnn.md). Dictamen: [dictamen previo](../ciencia/2026-12-26_1.4-dictamen-previo.md).
