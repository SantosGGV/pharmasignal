# 0097 · Motivo de salida «sigue» para una tarea a medias, con límite anti-bucle

- Fecha: 2026-12-20 · Tarea: 0.16 (0.16-sigue) · Estado: aceptada (decidida por el equipo; el motivo, el límite y su valor los fijó Santos en el encargo) · Agente: sesión principal; revisión de seguridad

## Contexto
El 18/12, en la 1.1, una sesión del supervisor se llenó a mitad de tarea. No había motivo de salida para eso y usó `motivo=atasco`: «Paro por tamaño de la sesión, no por un atasco. La siguiente sesión retoma en el paso 8». Desde la 0.16-atascos (ADR 0087), `autonomo.py` para del todo con un atasco, así que el modo autónomo se quedó parado sin necesitar a Santos.

## Opciones
Cómo se sale con la tarea a medias:
- (a) Motivo nuevo, `motivo=sigue rama=faseN/<id>-<nombre>`, que relanza con la misma tarea. **Elegida.**
- Relanzar también tras un atasco. Descartada: es el bucle de siete sesiones que cerró el ADR 0087.
- Deducirlo del texto («tamaño», «contexto»). Descartada: frágil.

Qué cuenta como avance:
- (b) Commits propios de la rama desde el principio de la racha, sin fusiones, sin lo que viene de origin/main y sin lo que ya tenía cualquier otra rama local. **Elegida.**
- Comparar solo la punta de la rama. Descartada: traer main la mueve sin avanzar en la tarea.
- Exigir que el commit cambie ficheros. Descartada por ahora: no impide un commit trivial, y el tope diario ya lo acota.

Dónde vive el límite:
- (c) `[autonomia] sesiones_sigue_max`, con 2 por defecto en el código si falta la clave. **Elegida.** La clave va en un parche aparte, porque un commit que toca `config.toml` lanza Spark (hook `referencia`) y ahora lo usa el modo autónomo.
- Commitear ya `config.toml`. Descartada por lo mismo; saltarse el hook no es una opción.

## Decisión
(a), (b) y (c). Con N sesiones «sigue» seguidas sin avance, `autonomo.py` para con estado «parado», el motivo en `estado.json`, `supervisor.log`, `estado.md` y la terminal, y código 1.

- La rama es la que dice la sesión, si existe en el clon; si no, la que tiene puesta el clon. Sin rama de tarea no hay avance.
- Un commit nuevo o cualquier otro motivo reinicia la cuenta. Una sesión cortada por el límite de uso no la reinicia, pero sus commits cuentan.
- Manda la última línea de motivo y la última rama del texto; antes mandaba la primera. Vale para todos los motivos.
- El prompt siguiente lleva la tarea y la rama, validadas, y nunca el texto libre de la sesión.

## Consecuencias
- El supervisor no usará «sigue» hasta que se aplique `docs/parches/0.16-sigue.patch` y se reinstale.
- Un commit vacío o trivial por sesión reinicia la cuenta. Lo acota `sesiones_dia_max` (12 al día).
- El parche pide «sigue» también cuando salta el aviso de límite de uso. La sesión siguiente se lanza enseguida, gasta una del tope diario y, si choca con el límite, espera como siempre.
- Un `sesiones_sigue_max` que no sea un entero de 1 en adelante no arranca (código 2).

## Revisión de seguridad
Una vuelta.
- «Hay que arreglar», corregido: el texto de la sesión llegaba a la terminal con controles C1 y bidi. El fallo ya existía con el atasco; `linea_saneada` los quita ahora en todos los casos.
- Opcionales aplicados: restar todas las puntas, validar el límite y usar la última coincidencia.
