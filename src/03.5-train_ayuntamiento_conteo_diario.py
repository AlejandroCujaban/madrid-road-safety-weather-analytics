"""Paso 03.5. Modelos de recuento diario por distrito sin meteorología."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Entrenar los recuentos diarios con calendario e historial
# QUÉ: Agregar el panel 02.1 a distrito-día y comparar cinco modelos y tres referencias.
# POR QUÉ: Es la referencia sin meteorología de los pasos 04.7 y 04.8.
# ==============================================================================
if __name__ == "__main__":
    execute("03.5", "ayuntamiento_conteo_diario", "diario")
