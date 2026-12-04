"""Paso 04.7. Recuento diario con la meteorología municipal de toda la ciudad."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Añadir la meteorología municipal diaria al paso 03.5
# QUÉ: Media de estaciones del mismo día (--desfase 0) o del anterior (--desfase 1).
# POR QUÉ: El mismo día es retrospectivo (pronóstico perfecto); el día anterior
# es lo que se conoce de verdad al predecir.
# ==============================================================================
if __name__ == "__main__":
    execute("04.7", "ayuntamiento_conteo_diario_meteo", "diario", "ayuntamiento")
