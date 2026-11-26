"""Paso 04.6. Entrena rf_estacion_meteo sobre el panel horario AEMET."""
from pyspark.ml import Pipeline
from pyspark.ml.classification import RandomForestClassifier

from aemet_hourly import VALUES
from aemet_training import execute, feature_stages


# ==============================================================================
# PASO 1: Preparar los predictores y el clasificador de este experimento
# QUÉ: Configurar RandomForestClassifier con las entradas correspondientes a rf_estacion_meteo.
# POR QUÉ: El umbral común se fija con la prevalencia de los años de entrenamiento.
# ==============================================================================
def build_pipeline(threshold):
    stages = feature_stages(station=True, weather=VALUES)
    classifier = RandomForestClassifier(numTrees=40, maxDepth=5, seed=42)
    classifier.setThresholds([1 - threshold, threshold])
    return Pipeline(stages=[*stages, classifier])


if __name__ == '__main__':
    execute('rf_estacion_meteo', '04.6', ['indicativo', *VALUES], build_pipeline)
