"""Textos de la vista geográfica sobre el sesgo de notificación fuera de EE. UU.

Salen del dictamen final de la 1.12 (secciones 10.1 a 10.3). Son funciones puras,
sin Streamlit, para poder probarlas. Ninguna cifra se escribe a mano: el mínimo
de reportes llega de config.GEOGRAFIA_MIN_REPORTES_PAIS a través del llamador.
"""


def _miles(n: int, es: bool) -> str:
    # 5.000 en español, 5,000 en inglés
    s = f"{int(n):,}"
    return s.replace(",", ".") if es else s


def aviso_fuera_eeuu(es: bool) -> str:
    # Aviso 10.1, sin cifras
    if es:
        return ("Fuera de EE. UU., la FDA solo exige a los fabricantes los casos "
                "graves e inesperados. Lo que llega a FAERS desde España, y desde "
                "los demás países de fuera de EE. UU., son casi solo casos "
                "notificados como graves, como cabe esperar de esa norma. Por eso, "
                "sus porcentajes de casos graves y sus señales no se pueden "
                "comparar con los de EE. UU., y no describen lo que se notifica "
                "en esos países. Una señal no es una prueba de causalidad.")
    return ("Outside the US, the FDA only requires manufacturers to submit serious "
            "and unexpected cases. What reaches FAERS from Spain, and from the "
            "other countries outside the US, is almost only cases reported as "
            "serious, consistent with that rule. So their shares of serious cases "
            "and their signals cannot be compared with those of the US, and they "
            "do not describe what gets reported in those countries. A signal is "
            "not proof of causation.")


def pie_mapa_gravedad(es: bool, minimo: int) -> str:
    # Pie 10.2 del mapa «Gravedad de lo que se notifica»
    m = _miles(minimo, es)
    if es:
        return (f"Porcentaje de notificaciones con desenlace mortal, solo en países "
                f"con al menos {m} reportes. Fuera de EE. UU., a FAERS llegan casi "
                f"solo casos notificados como graves, así que sus porcentajes "
                f"salen altos y no se pueden comparar con los de EE. UU. Un "
                f"porcentaje alto no quiere decir que los medicamentos causen más "
                f"muertes en ese país.")
    return (f"Share of reports with a fatal outcome, countries with at least {m} "
            f"reports only. From outside the US, FAERS receives almost only cases "
            f"reported as serious, so their shares are high and cannot be compared "
            f"with those of the US. A high share does not mean that medicines "
            f"cause more deaths in that country.")


def eje_peso_espana(es: bool) -> str:
    # Eje vertical 10.3. El denominador de geo_evolucion_espana son los casos
    # NACIONAL y geo_analizable del trimestre (analisis_geografico.py, demo_geo).
    return "% de los casos con país identificable" if es \
        else "% of cases with an identifiable country"


def nota_peso_espana(es: bool) -> str:
    # Nota al pie 10.3
    if es:
        return ("El denominador son los casos con país identificable. Entre 2020 y "
                "2022, parte de las notificaciones llegó sin país, así que parte "
                "de la variación de esos trimestres viene de cómo se codificó el "
                "país, no de cuánto se notificó desde España.")
    return ("The denominator is cases with an identifiable country. Between 2020 "
            "and 2022, part of the reports arrived without a country, so part of "
            "the change in those quarters comes from how the country was coded, "
            "not from how much was reported from Spain.")
