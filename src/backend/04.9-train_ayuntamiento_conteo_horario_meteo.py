"""Paso 04.9. Recuento horario con la estación municipal más cercana a cada distrito."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Añadir la meteorología horaria municipal al paso 03.6
# QUÉ: Misma hora (--desfase 0, variante B) u hora anterior (--desfase 1, variante C).
# POR QUÉ: La estación más cercana con dato cubre también los distritos sin
# estación propia, que en el panel 02.1 quedan sin meteorología.
# ==============================================================================
if __name__ == "__main__":
    execute("04.9", "ayuntamiento_conteo_horario_meteo", "horario", "ayuntamiento")
