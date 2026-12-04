"""Entrena, selecciona y evalúa RF_B: con meteorología."""
import argparse
from script_modules import load_script
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.classification import RandomForestClassifier
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import StringIndexer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

from output_formats import write_table_csv, report_csv
from training_comparison import register
from baseline_metrics import evaluate
from baseline_report import metric_definitions, model_summary

baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
FEATURES = baseline.FEATURES
KEYS = baseline.KEYS
PROCESSED = baseline.PROCESSED
inspect_split = baseline.inspect_split
split_panel = baseline.split_panel
from weather_features import BOUNDS, weather_stages

MODELS = ("historica", "logistica", "meteorologica")
NAME = "RF_B"
CANDIDATES = [{"numTrees": 50, "maxDepth": 5}, {"numTrees": 100, "maxDepth": 10}]
SEED = 42
ID = [*KEYS, "label"]


# ==============================================================================
# PASO 1: Preparar las categorías y variables de este modelo
# QUÉ: Preparar las categorías y variables de este modelo.
# POR QUÉ: El índice y la imputación solo deben aprender del periodo de ajuste.
# ==============================================================================
def preprocessing():
    stages, numeric = weather_stages()
    indices = [f"{col}_indice" for col in FEATURES]
    indexer = StringIndexer(inputCols=FEATURES, outputCols=indices, handleInvalid="keep")
    assembler = VectorAssembler(inputCols=indices + numeric, outputCol="features")
    return Pipeline(stages=[*stages, indexer, assembler])


# ==============================================================================
# PASO 2: Configurar el clasificador RF_B
# QUÉ: Configurar el clasificador RF_B.
# POR QUÉ: La semilla y el umbral deben conservarse al guardar el modelo.
# ==============================================================================
def classifier(params, threshold):
    return RandomForestClassifier(seed=SEED, **params).setThresholds([1 - threshold, threshold])


# ==============================================================================
# PASO 3: Obtener probabilidades y aplicar el umbral
# QUÉ: Obtener probabilidades y aplicar el umbral.
# POR QUÉ: La misma regla p > umbral debe usarse en candidatos y evaluación.
# ==============================================================================
def predict(model, data, name, threshold):
    probability = f"probabilidad_{name}"
    scores = model.transform(data).select(*ID, vector_to_array("probability")[1].alias(probability))
    return scores.withColumn(f"prediccion_{name}", (F.col(probability) > threshold).cast("int"))


# ==============================================================================
# PASO 4: Calcular las métricas de clasificación y probabilidad
# QUÉ: Calcular las métricas de clasificación y probabilidad.
# POR QUÉ: PR-AUC y Brier complementan los aciertos y errores al umbral fijo.
# ==============================================================================
def metrics(scores, name):
    result = evaluate(scores, name)
    roc = BinaryClassificationEvaluator(rawPredictionCol=f"probabilidad_{name}",
                                        metricName="areaUnderROC", numBins=0)
    result["roc_auc"] = roc.evaluate(scores)
    matrix = result["matriz_confusion"]
    result["accuracy"] = (matrix["tp"] + matrix["tn"]) / sum(matrix.values())
    return result


# ==============================================================================
# PASO 5: Elegir los parámetros con 2024
# QUÉ: Elegir los parámetros con 2024.
# POR QUÉ: No se puede utilizar 2025 para seleccionar la configuración.
# ==============================================================================
def select_params(train, validation, threshold):
    prep = preprocessing().fit(train)
    inputs = prep.transform(train).select("label", "features").cache()
    holdout = prep.transform(validation).select(*ID, "features").cache()
    holdout.show(2, truncate=False)
    trials = []
    try:
        for params in CANDIDATES:
            print(f"Validación interna {NAME}: {params}", flush=True)
            model = classifier(params, threshold).fit(inputs)
            scored = predict(model, holdout, "candidato", threshold).cache()
            try:
                result = metrics(scored, "candidato")
            finally:
                scored.unpersist()
            trials.append({"parametros": params, **result})
    finally:
        inputs.unpersist()
        holdout.unpersist()
    best = max(trials, key=lambda row: (row["pr_auc"], -row["brier"]))
    return best["parametros"], trials


# ==============================================================================
# PASO 6: Reajustar el ganador con los seis años 2019–2024
# QUÉ: Reajustar el ganador con los seis años 2019–2024.
# POR QUÉ: El pipeline definitivo conserva la preparación y el clasificador juntos.
# ==============================================================================
def fit_model(train, directory, threshold):
    year = F.year("fecha_hora")
    inner = train.filter(year.between(2019, 2023))
    validation = train.filter(year == 2024)
    inspect_split(inner, "Ajuste interno 2019–2023")
    inspect_split(validation, "Validación interna 2024")
    params, trials = select_params(inner, validation, threshold)
    for trial in trials:
        print(f"{NAME} · 2024 · {trial['parametros']} · "
              f"PR-AUC={trial['pr_auc']:.6f} · Brier={trial['brier']:.6f}", flush=True)
    print(f"Reajuste {NAME} con {params}", flush=True)
    stages = preprocessing().getStages() + [classifier(params, threshold)]
    model = Pipeline(stages=stages).fit(train)
    model.transform(train.limit(3)).select(*KEYS, "probability").show(3, truncate=False)
    model.write().save(str(directory / NAME))
    return {NAME: {"seleccion": params, "candidatos_2024": trials}}


# ==============================================================================
# PASO 7: Validar las claves y etiquetas de evaluación
# QUÉ: Validar las claves y etiquetas de evaluación.
# POR QUÉ: Una unión no debe perder ni multiplicar franjas distrito-hora.
# ==============================================================================
def verify_sample(paired, names, expected):
    valid = ((F.year("fecha_hora") == 2025) & F.col("label").isin(0, 1)
             & F.col("en_panel").isNotNull())
    for name in names:
        valid = valid & F.col(f"probabilidad_{name}").between(0.0, 1.0)
    summary = paired.agg(F.count("*").alias("filas"), F.countDistinct(*KEYS).alias("claves"),
                         F.count_if(~F.coalesce(valid, F.lit(False))).alias("invalidas"),
                         F.sum("label").alias("positivas")).first().asDict()
    if summary["filas"] != expected or summary["claves"] != expected or summary["invalidas"]:
        raise ValueError(f"Claves, etiquetas o probabilidades incompatibles: {summary}")
    return summary


# ==============================================================================
# PASO 8: Alinear este modelo con las referencias de 2025
# QUÉ: Alinear este modelo con las referencias de 2025.
# POR QUÉ: Cada estimación debe evaluarse sobre las mismas casillas.
# ==============================================================================
def paired_scores(spark, valid, directory, threshold):
    references = spark.read.parquet(str(PROCESSED / "04.1-modelo_meteorologico" / "predicciones_2025"))
    columns = [f"probabilidad_{name}" for name in MODELS]
    paired = valid.select(*ID, F.lit(True).alias("en_panel"))
    paired = paired.join(references.select(*ID, *columns), ID, "full")
    for name in MODELS:
        decision = F.col(f"probabilidad_{name}") > threshold
        paired = paired.withColumn(f"prediccion_{name}", decision.cast("int"))
    model = PipelineModel.load(str(directory / NAME))
    paired = paired.join(predict(model, valid, NAME, threshold), ID, "full")
    return paired


# ==============================================================================
# PASO 9: Contrastar las referencias guardadas
# QUÉ: Contrastar las referencias guardadas.
# POR QUÉ: Una discrepancia señala cambios de datos, umbral o cálculo.
# ==============================================================================
def verify_reference(results, stored, name):
    for key in ("pr_auc", "brier", "precision", "recall", "f1"):
        if not isclose(results[name][key], stored[name][key], abs_tol=1e-10):
            raise ValueError(f"Métrica incompatible con el resultado previo: {name}, {key}")
    if results[name]["matriz_confusion"] != stored[name]["matriz_confusion"]:
        raise ValueError(f"Matriz incompatible con el resultado previo: {name}")


# ==============================================================================
# PASO 10: Describir el modelo y explicar sus resultados
# QUÉ: Describir el modelo y explicar sus resultados.
# POR QUÉ: El JSON debe ser legible y distinguir esta ejecución de las otras.
# ==============================================================================
def describe(threshold, selected, results, sample):
    name = NAME
    weather = True
    explanations = metric_definitions()
    explanations.update({
        'roc_auc': 'ROC-AUC: capacidad de ordenar positivos por encima de negativos; mayor es mejor. Revisar también PR-AUC por el desbalance.',
        'accuracy': 'Accuracy: (TP+TN)/total. Proporción de aciertos; puede ser alta al predecir siempre la clase mayoritaria.',
        'numTrees': 'Número de árboles del Random Forest; combina sus estimaciones.',
        'maxDepth': 'Profundidad máxima de cada árbol; mayor profundidad permite relaciones más complejas.',
        'maxIter': 'Número máximo de etapas de boosting en GBT; cada etapa corrige errores del conjunto anterior.',
    })
    return {'modelo': name, 'algoritmo': 'Random Forest' if name.startswith('RF') else 'Gradient Boosted Trees',
            'con_meteorologia': weather, 'features': [*FEATURES, *(list(BOUNDS) if weather else [])],
            'alcance': 'Retrospectivo: usa meteorología de la hora objetivo.' if weather else 'Distrito y calendario conocidos antes de la hora objetivo.',
            'anios_entrenamiento': list(range(2019, 2025)), 'validacion': 2025, 'reserva_final': 2026,
            'seleccion_temporal': 'Ajuste 2019–2023; selección en 2024 por mayor PR-AUC y menor Brier en empate; reajuste 2019–2024.',
            'semilla': 42, 'umbral': threshold, 'muestra_2025': sample,
            'seleccion': selected, 'evaluacion_2025': results, 'explicaciones': explanations,
            'resumen_validacion': model_summary(results, name) if name in results else {}}


# ==============================================================================
# PASO 11: Evaluar el modelo recargado en 2025
# QUÉ: Evaluar el modelo recargado en 2025.
# POR QUÉ: Las métricas deben corresponder al pipeline que se va a reutilizar.
# ==============================================================================
def evaluate_model(spark, valid, directory, threshold, base, previous):
    name = NAME
    paired = paired_scores(spark, valid, directory, threshold).cache()
    try:
        names = [*MODELS, name]
        sample = verify_sample(paired, names, valid.count())
        results = {key: metrics(paired, key) for key in names}
        for key in MODELS:
            verify_reference(results, previous, key)
            if key in base:
                verify_reference(results, base, key)
        paired.drop('en_panel').write.parquet(str(directory / 'predicciones_2025'))
        write_table_csv(paired.drop('en_panel'), directory / 'predicciones_2025.csv')
        paired.select(*KEYS, 'label', f'probabilidad_{name}').show(3, truncate=False)
        for key, values in results.items():
            print(f"{key}: PR-AUC={values['pr_auc']:.6f}, Brier={values['brier']:.6f}, "
                  f"Precision={values['precision']:.2%}, Recall={values['recall']:.2%}", flush=True)
        return results, sample
    finally:
        paired.unpersist()


# ==============================================================================
# PASO 12: Ejecutar y publicar el experimento completo
# QUÉ: Ejecutar y publicar el experimento completo.
# POR QUÉ: El destino temporal evita publicar resultados incompletos.
# ==============================================================================
def run(spark, output):
    name = NAME
    if output.exists():
        raise FileExistsError(f'La salida ya existe: {output}')
    base = json.loads((PROCESSED / '03.1-ayuntamiento_lr_calendario/metricas.json').read_text())
    previous = json.loads((PROCESSED / '04.1-modelo_meteorologico/metricas.json').read_text())
    threshold = base['umbral']
    train, valid = split_panel(spark.read.parquet(str(PROCESSED / '02-panel_distrito_hora')), BOUNDS)
    if threshold != previous['umbral'] or threshold != inspect_split(train, 'Entrenamiento 2019–2024'):
        raise ValueError('El umbral no corresponde al panel o a las referencias.')
    train = train.repartition(8, *KEYS).sortWithinPartitions(*KEYS).cache()
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with TemporaryDirectory(prefix='.modelo-', dir=output.parent) as tmp:
            directory = Path(tmp) / 'resultado'
            selected = fit_model(train, directory, threshold)
            results, sample = evaluate_model(spark, valid, directory, threshold, base, previous)
            report = describe(threshold, selected, results, sample)
            (directory / 'metricas.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
            report_csv(directory / 'metricas.json')
            directory.rename(output)
    finally:
        train.unpersist()
    print(f'{name}: resultados guardados en {output}', flush=True)


# ==============================================================================
# PASO 13: Validar las entradas e iniciar Spark
# QUÉ: Validar las entradas e iniciar Spark.
# POR QUÉ: Los errores de orden deben detectarse antes de entrenar.
# ==============================================================================
def main():
    name = NAME
    parser = argparse.ArgumentParser(description=f'Entrena y evalúa solo {name}; A=calendario, B=calendario y meteorología.')
    parser.add_argument('--output', type=Path, default=PROCESSED / "04.3-rf_b")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f'La salida ya existe: {args.output}. Usa --output con otra ruta.')
    for path in ['02-panel_distrito_hora', '03.1-ayuntamiento_lr_calendario/metricas.json',
                 '03.1-ayuntamiento_lr_calendario/predicciones_2025', '04.1-modelo_meteorologico/metricas.json',
                 '04.1-modelo_meteorologico/predicciones_2025']:
        if not (PROCESSED / path).exists():
            parser.error(f'Falta {path}. Completa los pasos 02, 03 y 04.1 primero.')
    print(f'Inicio {name}: salida {args.output}', flush=True)
    spark = (SparkSession.builder.master('local[8]').appName(f'Entrenamiento_{name}')
             .config('spark.sql.session.timeZone', 'Europe/Madrid')
             .config('spark.driver.memory', '5g')
             .config('spark.sql.shuffle.partitions', '8').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    try:
        run(spark, args.output)
        register(args.output, PROCESSED / "02-panel_distrito_hora")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
