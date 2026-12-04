"""Paso 04.8. Recuento diario con la meteorología diaria AEMET del paso 02.2."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Añadir el diario AEMET medio de los distritos con estación
# QUÉ: Mismo día (--desfase 0) o día anterior (--desfase 1).
# POR QUÉ: Contrastar si una segunda fuente cambia la conclusión del paso 04.7.
# ==============================================================================
if __name__ == "__main__":
    execute("04.8", "aemet_conteo_diario_meteo", "diario", "aemet")
