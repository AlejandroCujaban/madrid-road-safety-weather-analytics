"""Paso 03.6. Modelos de recuento por distrito y hora sin meteorología."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Entrenar los recuentos horarios con calendario e historial
# QUÉ: Predecir accidentes por distrito-hora y elegir el modelo por devianza.
# POR QUÉ: Con los 21 distritos se registra en la tabla comparativa como variante
# A, convirtiendo la tasa en P(≥1 accidente) con el umbral del paso 03.1.
# ==============================================================================
if __name__ == "__main__":
    execute("03.6", "ayuntamiento_conteo_horario", "horario")
