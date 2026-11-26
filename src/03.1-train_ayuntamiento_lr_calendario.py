"""Paso 03.1. Entrena la referencia de calendario y distrito del Ayuntamiento."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.feature import OneHotEncoder, StringIndexer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

from output_formats import write_table_csv, report_csv
from project_paths import AYUNTAMIENTO
from training_comparison import path_label, register
from baseline_metrics import evaluate
from baseline_report import explain_metrics

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = AYUNTAMIENTO
FEATURES = ["cod_distrito", "hora_del_dia", "dia_semana", "mes"]
KEYS = ["cod_distrito", "fecha_hora"]
HISTORY_KEYS = FEATURES[:3]


# ==============================================================================
# PASO 1: Seleccionar columnas y separar los años
# QUÉ: Preparar la entrada de aprendizaje y los cortes del panel validado.
# POR QUÉ: Las columnas posteriores al accidente no deben llegar al modelo.
# ==============================================================================
def split_panel(panel, extra_columns=()):
    data = panel.select("fecha_hora", "anio", *FEATURES, *extra_columns, "label")
    train = data.where(F.col("anio").between(2019, 2024)).drop("anio")
    validation = data.where(F.col("anio") == 2025).drop("anio")
    train.printSchema()
    return train, validation


# ==============================================================================
# PASO 2: Inspeccionar las clases y fijar el umbral con entrenamiento
# QUÉ: Contar clases y nulos críticos. Usar la tasa de positivos de entrenamiento.
# POR QUÉ: Un umbral común identifica riesgo por encima de la frecuencia base
# y queda fijado antes de consultar el rendimiento en 2025.
# ==============================================================================
def inspect_split(data, name):
    missing = [F.count_if(F.col(col).isNull()).alias(col) for col in FEATURES]
    row = data.agg(F.count("*").alias("rows"), F.count_if(F.col("label") == 1).alias("positive"),
                   F.count_if(F.col("label") == 0).alias("negative"), *missing).first()
    if not row.positive or not row.negative or row.positive + row.negative != row.rows:
        raise ValueError(f"{name} debe contener ambas clases y etiquetas válidas.")
    print(f"{name}: {row.rows} filas, {row.positive} positivas y {row.negative} negativas.")
    for col in FEATURES:
        print(f"  {col}: {row[col] / row.rows:.2%} nulos")
    if any(row[col] for col in FEATURES):
        raise ValueError(f"Hay predictores nulos en {name}.")
    return row.positive / row.rows


# ==============================================================================
# PASO 3: Entrenar el pipeline de regresión logística
# QUÉ: Codificar categorías, armar el vector y ajustar la regresión.
# POR QUÉ: El código numérico de una categoría no representa una distancia.
# Guardar las etapas juntas conserva la codificación al cargar el modelo.
# ==============================================================================
def fit_model(train, threshold, preprocessing=(), numeric_features=()):
    indices = [f"{col}_indice" for col in FEATURES]
    encoded = [f"{col}_vector" for col in FEATURES]
    indexer = StringIndexer(inputCols=FEATURES, outputCols=indices, handleInvalid="keep")
    encoder = OneHotEncoder(inputCols=indices, outputCols=encoded, handleInvalid="keep")
    assembler = VectorAssembler(inputCols=[*encoded, *numeric_features], outputCol="features")
    logistic = LogisticRegression(regParam=0.001, maxIter=50, threshold=threshold)
    model = Pipeline(stages=[*preprocessing, indexer, encoder, assembler, logistic]).fit(train)
    print(f"Regresión ajustada con {model.stages[-1].numFeatures} componentes.")
    return model


# ==============================================================================
# PASO 4: Construir la referencia y puntuar las casillas de 2025
# QUÉ: Calcular frecuencias históricas y añadir ambas probabilidades a cada clave.
# POR QUÉ: Comparar exactamente las mismas casillas. Para una combinación nueva,
# la frecuencia global de entrenamiento permite emitir una probabilidad.
# ==============================================================================
def score_validation(model, train, validation, threshold):
    rates = train.groupBy(*HISTORY_KEYS).agg(F.avg("label").alias("probabilidad_historica"))
    scored = model.transform(validation)
    scored = scored.withColumn("probabilidad_logistica", vector_to_array("probability")[1])
    scored = scored.join(F.broadcast(rates), HISTORY_KEYS, "left")
    scored = scored.fillna({"probabilidad_historica": threshold})
    scored = scored.select(*KEYS, "label", "probabilidad_logistica", "probabilidad_historica")
    for name in ("logistica", "historica"):
        decision = F.col(f"probabilidad_{name}") > threshold
        scored = scored.withColumn(f"prediccion_{name}", decision.cast("int"))
    return scored, rates


# ==============================================================================
# PASO 5: Guardar y verificar un conjunto completo de resultados
# QUÉ: Publicar el pipeline, frecuencias, predicciones y métricas de validación.
# POR QUÉ: Un directorio completo permite repetir inferencia y comparar modelos.
# ==============================================================================
def save_results(model, rates, scored, validation, metrics, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".baseline-", dir=output.parent) as directory:
        staging = Path(directory) / "resultado"
        model_path = staging / "modelo"
        model.write().save(str(model_path))
        sample = validation.select(*FEATURES).limit(5).cache()
        before = model.transform(sample).select(*FEATURES, "probability")
        loaded = PipelineModel.load(str(model_path))
        after = loaded.transform(sample).select(*FEATURES, "probability")
        try:
            if before.exceptAll(after).count() or after.exceptAll(before).count():
                raise ValueError("La recarga cambió las probabilidades de la muestra.")
        finally:
            sample.unpersist()
        rates.write.parquet(str(staging / "frecuencias_historicas"))
        write_table_csv(rates, staging / "frecuencias_historicas.csv")
        scored.write.parquet(str(staging / "predicciones_2025"))
        write_table_csv(scored, staging / "predicciones_2025.csv")
        explain_metrics(metrics)
        (staging / "metricas.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report_csv(staging / "metricas.json")
        staging.rename(output)


# ==============================================================================
# PASO 6: Coordinar el entrenamiento y la evaluación
# QUÉ: Ajustar con el pasado y guardar una evaluación sobre el año siguiente.
# POR QUÉ: La metodología se podrá repetir cuando se incorpore meteorología.
# ==============================================================================
def run_baseline(panel, output, panel_path=None):
    if output.exists():
        raise FileExistsError(f"La salida ya existe: {output}")
    train, validation = split_panel(panel)
    threshold = inspect_split(train, "Entrenamiento 2019–2024")
    inspect_split(validation, "Validación 2025")
    model = fit_model(train, threshold)
    scored, rates = score_validation(model, train, validation, threshold)
    scored.persist()
    try:
        scored.show(5, truncate=False)
        metrics = {"entrenamiento": [2019, 2024], "validacion": 2025, "umbral": threshold}
        if panel_path is not None:
            metrics['panel'] = path_label(panel_path)
        logistic = model.stages[-1]
        metrics["ajuste"] = {
            "total_iterations": logistic.summary.totalIterations,
            "objective_history": list(logistic.summary.objectiveHistory),
            "max_iter": logistic.getMaxIter(), "reg_param": logistic.getRegParam(),
        }
        for name in ("logistica", "historica"):
            metrics[name] = evaluate(scored, name)
        save_results(model, rates, scored, validation, metrics, output)
        print(f"Resultados guardados en {output}")
    finally:
        scored.unpersist()


# ==============================================================================
# PASO 7: Ejecutar desde la raíz del repositorio
# QUÉ: Abrir el Parquet en una sesión Spark con el calendario de Madrid.
# POR QUÉ: La representación de la clave temporal sigue la convención del panel.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, default=PROCESSED / "02-panel_distrito_hora")
    parser.add_argument("--output", type=Path, default=PROCESSED / "03.1-ayuntamiento_lr_calendario")
    parser.add_argument("--explain-only", "--report-only", dest="explain_only", action="store_true",
                        help="Añade explicaciones a metricas.json sin entrenar ni iniciar Spark")
    args = parser.parse_args()
    if args.explain_only:
        metrics = json.loads((args.output / "metricas.json").read_text(encoding="utf-8"))
        explain_metrics(metrics)
        (args.output / "metricas.json").write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report_csv(args.output / "metricas.json")
        print(f"Métricas explicadas: {args.output / 'metricas.json'}")
        return
    spark = (SparkSession.builder.appName("ModeloBaseAccidentes").master("local[2]")
             .config("spark.sql.session.timeZone", "Europe/Madrid")
             .config("spark.sql.shuffle.partitions", "8").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        run_baseline(spark.read.parquet(str(args.panel)), args.output, args.panel)
        register(args.output, args.panel)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
