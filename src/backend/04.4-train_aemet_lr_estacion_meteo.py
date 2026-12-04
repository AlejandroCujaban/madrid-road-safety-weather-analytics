"""Paso 04.4. Entrena lr_estacion_meteo sobre el panel horario AEMET."""
from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression

from aemet_hourly import VALUES
from aemet_training import execute, feature_stages


# ==============================================================================
# PASO 1: Preparar los predictores y el clasificador de este experimento
# QUÉ: Configurar LogisticRegression con las entradas correspondientes a lr_estacion_meteo.
# POR QUÉ: El umbral común se fija con la prevalencia de los años de entrenamiento.
# ==============================================================================
def build_pipeline(threshold):
    stages = feature_stages(station=True, weather=VALUES)
    classifier = LogisticRegression(maxIter=50, regParam=0.001, standardization=False, threshold=threshold)
    return Pipeline(stages=[*stages, classifier])


if __name__ == '__main__':
    execute('lr_estacion_meteo', '04.4', ['indicativo', *VALUES], build_pipeline)
