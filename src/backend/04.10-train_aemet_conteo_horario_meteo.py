"""Paso 04.10. Recuento horario con la meteorología diaria AEMET."""
from count_experiments import execute


# ==============================================================================
# PASO 1: Aplicar el valor diario AEMET a todas las horas del día
# QUÉ: Mismo día (--desfase 0, variante D) o día anterior (--desfase 1, variante E).
# POR QUÉ: AEMET no publica valores horarios en este conjunto; se contrasta si
# el tiempo del día ayuda a predecir la hora.
# ==============================================================================
if __name__ == "__main__":
    execute("04.10", "aemet_conteo_horario_meteo", "horario", "aemet")
