"""Paso 03.2. Entrena lr_estacion sobre el panel horario AEMET."""
from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression

from aemet_training import execute, feature_stages


# ==============================================================================
# PASO 1: Preparar los predictores y el clasificador de este experimento
# QUÉ: Configurar LogisticRegression con las entradas correspondientes a lr_estacion.
# POR QUÉ: El umbral común se fija con la prevalencia de los años de entrenamiento.
# ==============================================================================
def build_pipeline(threshold):
    stages = feature_stages(station=True, weather=[])
    classifier = LogisticRegression(maxIter=50, regParam=0.001, standardization=False, threshold=threshold)
    return Pipeline(stages=[*stages, classifier])


if __name__ == '__main__':
    execute('lr_estacion', '03.2', ['indicativo'], build_pipeline)
