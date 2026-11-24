"""Preparación meteorológica compartida por regresión y árboles."""
from pyspark.ml.feature import Imputer, SQLTransformer

# Intervalos de plausibilidad para Madrid (°C, mm, %, m/s).
BOUNDS = {"temperatura": (-40, 60), "precipitacion": (0, 300),
          "humedad_relativa": (0, 100), "velocidad_viento": (0, 100)}


# ==============================================================================
# PASO 1: Preparar mediciones e indicadores de ausencia
# QUÉ: Limpiar valores inválidos e imputar con medias del periodo de ajuste.
# POR QUÉ: Distinguir precipitación cero de medición ausente y evitar fuga temporal.
# ==============================================================================
def weather_stages():
    expressions = []
    clean_cols = []
    filled_cols = []
    flags = []
    for name, (low, high) in BOUNDS.items():
        valid = f"{name} BETWEEN {low} AND {high}"
        clean = f"{name}_valida"
        flag = f"{name}_ausente"
        expressions.append(f"CASE WHEN {valid} THEN {name} END AS {clean}")
        expressions.append(f"CASE WHEN {valid} THEN 0 ELSE 1 END AS {flag}")
        clean_cols.append(clean)
        flags.append(flag)
        filled_cols.append(f"{name}_imputada")
    cleaning = SQLTransformer(statement="SELECT *, " + ", ".join(expressions) + " FROM __THIS__")
    imputer = Imputer(inputCols=clean_cols, outputCols=filled_cols, strategy="mean")
    return [cleaning, imputer], filled_cols + flags
