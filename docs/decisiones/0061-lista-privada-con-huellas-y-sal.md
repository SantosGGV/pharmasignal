# 0061 · La lista privada de términos se guarda como huellas con sal

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto, revisada por seguridad
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
El hook de la sala descarta las líneas que contienen un término de la lista privada. La sala no puede ver la lista en claro. El filtro debe dar el mismo resultado que `grep -iF`.

## Opciones
- A. Modo de cadena en `terminos_prohibidos.sh`. Un proceso por evento. Descartada por coste.
- B. sha256 sin sal. Descartada: términos comunes se comprueban por fuerza bruta.
- C. Huellas con sal, con NFC y minúsculas, y ventanas por longitud. Reproduce la semántica de `grep -iF`; comprobada con 300 cadenas. **Elegida.**
- D. No filtrar. Descartada.

## Decisión
Opción C. El fallo es cerrado: sin huellas, o con huellas ausentes o viejas, el hook no guarda texto libre. La comparación se hace antes de recortar la línea.

## Consecuencias
- Debilidad aceptada por seguridad: la longitud de cada término y la sal están en el mismo fichero. Ese fichero tiene permisos 0600 y `deny` en Claude Code.
- `CLAUDE.md` dice que solo `terminos_prohibidos.sh` lee la lista. Ahora también la lee `preparar_terminos.py`. Cambiar ese texto de `CLAUDE.md` es la puerta P7: queda para Santos.
