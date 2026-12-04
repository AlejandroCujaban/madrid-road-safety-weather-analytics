"""Compara estación y climatología diaria AEMET en las mismas horas de Madrid."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.ml import PipelineModel
from pyspark.ml.feature import Imputer, OneHotEncoder, StandardScaler, StringIndexer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

from aemet_daily import assert_unique
from aemet_http import save_json
from baseline_metrics import evaluate
from baseline_report import metric_definitions
from training_comparison import register, path_label, AEMET, MUNICIPAL

from project_paths import AEMET as PROCESSED
from output_formats import write_table_csv
# ==============================================================================
# PASO 1: Separar años y comprobar la prevalencia común
# QUÉ: Leer las mismas horas para todos los modelos y reservar 2026.
# POR QUÉ: La prevalencia histórica fija el umbral sin consultar la validación.
# ==============================================================================
def split_panel(spark, path, weather):
    data = spark.read.parquet(str(path))
    if 'label' not in data.columns:
        labels = spark.read.parquet(str(MUNICIPAL)).select('fecha_hora', 'cod_distrito', 'label')
        assert_unique(labels, ['cod_distrito', 'fecha_hora'], 'Etiquetas municipales')
        data = data.join(labels, ['cod_distrito', 'fecha_hora'], 'inner')
    data = data.select('fecha_hora', 'indicativo', 'label', *weather)
    for name in weather:
        text = F.regexp_replace(F.trim(F.col(name).cast('string')), ',', '.')
        number = F.when(text.rlike(r'^[+-]?(\d+(\.\d*)?|\.\d+)$'), text.cast('double'))
        data = data.withColumn(name, number)
    data = data.withColumn('anio', F.year('fecha_hora')).filter(F.col('anio').between(2019, 2025))
    data.printSchema()
    assert_unique(data, ['indicativo', 'fecha_hora'], 'Panel AEMET de modelado')
    train = data.filter(F.col('anio') <= 2024).cache()
    valid = data.filter(F.col('anio') == 2025).cache()
    report = {}
    for name, frame in [('entrenamiento', train), ('validacion', valid)]:
        summary = frame.agg(F.count('*').alias('horas'), F.sum('label').alias('positivas'),
                            F.countDistinct('indicativo').alias('estaciones')).first().asDict()
        if summary['estaciones'] != 5 or not 0 < summary['positivas'] < summary['horas']:
            raise ValueError(f'Muestra incompleta para {name}: {summary}')
        report[name] = summary
    print(json.dumps(report), flush=True)
    return train, valid, report


# ==============================================================================
# PASO 2: Codificar la estación y estandarizar la meteorología en el pipeline
# QUÉ: Crear únicamente las transformaciones de las entradas de cada experimento.
# POR QUÉ: El indicativo es categórico y cada magnitud tiene una unidad distinta.
# ==============================================================================
def feature_stages(station, weather):
    stages, vectors = [], []
    if station:
        stages.append(StringIndexer(inputCol='indicativo', outputCol='estacion_idx'))
        stages.append(OneHotEncoder(inputCol='estacion_idx', outputCol='estacion_vec', dropLast=False))
        vectors.append('estacion_vec')
    if weather:
        imputed = [f'{name}_imputado' for name in weather]
        stages.append(Imputer(inputCols=weather, outputCols=imputed, strategy='mean'))
        stages.append(VectorAssembler(inputCols=imputed, outputCol='clima'))
        stages.append(StandardScaler(inputCol='clima', outputCol='clima_escalado', withMean=True, withStd=True))
        vectors.append('clima_escalado')
    return [*stages, VectorAssembler(inputCols=vectors, outputCol='features')]


# ==============================================================================
# PASO 3: Recargar cada modelo y evaluar sus probabilidades en 2025
# QUÉ: Medir discriminación, calidad de probabilidades y aciertos al mismo umbral.
# POR QUÉ: Verificar el artefacto guardado permite reproducir las decisiones.
# ==============================================================================
def fit_and_evaluate(name, pipeline, train, valid, report, directory):
    print(f'Entrenando {name}', flush=True)
    model = pipeline.fit(train)
    path = str(directory / name)
    model.save(path)
    output = PipelineModel.load(path).transform(valid)
    scored = output.select('fecha_hora', 'indicativo', 'label',
                           vector_to_array('probability')[1].alias('probabilidad_modelo'),
                           F.col('prediction').cast('int').alias('prediccion_modelo')).cache()
    try:
        scored.show(3, truncate=False)
        metrics = evaluate(scored, 'modelo')
        if sum(metrics['matriz_confusion'].values()) != report['validacion']['horas']:
            raise ValueError(f'{name} no evaluó todas las horas de validación.')
        scored.write.parquet(str(directory / 'predicciones_2025'))
        write_table_csv(scored, directory / 'predicciones_2025.csv')
        return metrics
    finally:
        scored.unpersist()


# ==============================================================================
# PASO 4: Publicar un solo entrenamiento y sus métricas
# QUÉ: Guardar el pipeline recargado, sus entradas y la evaluación de 2025.
# POR QUÉ: Cada modelo se puede volver a ejecutar y comparar por separado.
# ==============================================================================
def train_model(spark, args, name, inputs, build_pipeline):
    weather = [field for field in inputs if field != 'indicativo']
    train, valid, sample = split_panel(spark, args.panel, weather)
    threshold = sample['entrenamiento']['positivas'] / sample['entrenamiento']['horas']
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.modelo-aemet-', dir=args.output.parent) as tmp:
        directory = Path(tmp) / 'resultado'
        directory.mkdir()
        pipeline = build_pipeline(threshold)
        scores = fit_and_evaluate(name, pipeline, train, valid, sample, directory)
        estimator = pipeline.getStages()[-1]
        params = {p.name: estimator.getOrDefault(p) for p in estimator.params
                  if p.name in ('maxIter', 'regParam', 'numTrees', 'maxDepth', 'seed')}
        save_json(directory / 'metricas.json', {
            'objetivo': 'Al menos un accidente registrado en el distrito durante la hora.',
            'anios_entrenamiento': list(range(2019, 2025)), 'anio_validacion': 2025, 'reserva': 2026,
            'panel': path_label(args.panel), 'muestras': sample, 'umbral': threshold, 'entradas': {name: inputs},
            'alcance': 'Contexto diario y lluvia horaria reconstruida con supuestos, uso retrospectivo.' if weather else 'Riesgo por estación.',
            'parametros': params, 'modelos': {name: scores}, 'explicaciones': metric_definitions()})
        directory.rename(args.output)
    register(args.output, args.panel)


# ==============================================================================
# PASO 5: Abrir el panel y ejecutar el modelo elegido por el script
# QUÉ: Compartir rutas, validación de argumentos y configuración de Spark.
# POR QUÉ: Todas las variantes deben usar el mismo corte horario y zona local.
# ==============================================================================
def execute(name, step, inputs, build_pipeline):
    parser = argparse.ArgumentParser(description=f'Entrena únicamente {name} con AEMET.')
    parser.add_argument('--panel', type=Path, default=AEMET)
    parser.add_argument('--output', type=Path, default=PROCESSED / f'{step}-aemet_{name}')
    args = parser.parse_args()
    if not args.panel.is_dir():
        parser.error(f'Falta el panel compacto de 02.3: {args.panel}')
    if args.output.exists():
        parser.error(f'Ya existe {args.output}. Usa otra ruta con --output.')
    spark = (SparkSession.builder.master('local[4]').appName('ComparacionAemet')
             .config('spark.sql.session.timeZone', 'Europe/Madrid')
             .config('spark.sql.shuffle.partitions', '8').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    try:
        train_model(spark, args, name, inputs, build_pipeline)
    finally:
        spark.stop()
