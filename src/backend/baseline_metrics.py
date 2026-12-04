"""Métricas binarias y calibración para comparar modelos en las mismas casillas."""

from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.sql import functions as F


# ==============================================================================
# PASO 1: Medir la probabilidad antes de aplicar el umbral
# QUÉ: Comparar probabilidad y frecuencia observada por tramos de 0,1.
# POR QUÉ: Brier y la tabla muestran si el riesgo estimado refleja lo observado.
# ==============================================================================
def calibration(scored, probability):
    bucket = F.least(F.floor(probability * 10), F.lit(9))
    rows = scored.groupBy(bucket.alias("tramo")).agg(
        F.count("*").alias("filas"),
        F.avg(probability).alias("probabilidad_media"),
        F.avg("label").alias("frecuencia_observada"),
    ).orderBy("tramo")
    return [row.asDict() for row in rows.collect()]


# ==============================================================================
# PASO 2: Medir decisiones y ordenación de riesgos
# QUÉ: Calcular matriz de confusión, precision, recall, F1 y área bajo PR.
# POR QUÉ: En clases desbalanceadas importa cuántas alertas aciertan y cuántos
# positivos se detectan. PR-AUC resume la ordenación en distintos umbrales.
# ==============================================================================
def evaluate(scored, name):
    label = F.col("label")
    predicted = F.col(f"prediccion_{name}")
    column = f"probabilidad_{name}"
    probability = F.col(column)
    row = scored.agg(
        F.count_if((label == 1) & (predicted == 1)).alias("tp"),
        F.count_if((label == 0) & (predicted == 1)).alias("fp"),
        F.count_if((label == 0) & (predicted == 0)).alias("tn"),
        F.count_if((label == 1) & (predicted == 0)).alias("fn"),
        F.avg((probability - label) ** 2).alias("brier"),
    ).first()
    precision = row.tp / (row.tp + row.fp) if row.tp + row.fp else 0.0
    recall = row.tp / (row.tp + row.fn) if row.tp + row.fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    evaluator = BinaryClassificationEvaluator(rawPredictionCol=column, metricName="areaUnderPR",
                                               numBins=0)
    return {"precision": precision, "recall": recall, "f1": f1,
            "pr_auc": evaluator.evaluate(scored), "brier": row.brier,
            "matriz_confusion": {key: row[key] for key in ("tn", "fp", "fn", "tp")},
            "calibracion": calibration(scored, probability)}
