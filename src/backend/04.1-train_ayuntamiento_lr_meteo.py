"""Paso 04.1: regresión meteorológica frente a las referencias del paso 03.1."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

from output_formats import write_table_csv, report_csv
from training_comparison import path_label, register
from baseline_metrics import evaluate
from baseline_report import metric_definitions, model_summary
from script_modules import load_script

baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
KEYS = baseline.KEYS
PROCESSED = baseline.PROCESSED
fit_model = baseline.fit_model
inspect_split = baseline.inspect_split
split_panel = baseline.split_panel

from weather_features import BOUNDS, weather_stages

MODELS = ("historica", "logistica", "meteorologica")


# ==============================================================================
# PASO 2: Puntuar y emparejar las predicciones
# QUÉ: Unir por distrito, instante absoluto y etiqueta con la salida de fase 2.
# POR QUÉ: Una diferencia de claves, etiquetas o cardinalidad invalida la tabla.
# ==============================================================================
def paired_predictions(model, valid, baseline, threshold):
    weather = model.transform(valid)
    weather = weather.withColumn("probabilidad_meteorologica", vector_to_array("probability")[1])
    weather = weather.withColumn("prediccion_meteorologica",
                                 (F.col("probabilidad_meteorologica") > threshold).cast("int"))
    flags = [f"{name}_ausente" for name in BOUNDS]
    weather = weather.select(*KEYS, "label", *flags, "probabilidad_meteorologica",
                             "prediccion_meteorologica")
    paired = baseline.join(weather, [*KEYS, "label"], "full").persist()
    missing = [F.count_if(F.col(f"probabilidad_{name}").isNull()).alias(name) for name in MODELS]
    summary = paired.agg(F.count("*").alias("filas"), F.countDistinct(*KEYS).alias("claves"),
                         F.sum("label").alias("positivas"), *missing,
                         *[F.sum(col).alias(col) for col in flags]).first().asDict()
    if not summary["filas"] or summary["filas"] != summary["claves"] or any(summary[n] for n in MODELS):
        paired.unpersist()
        raise ValueError(f"Las muestras de evaluación no coinciden uno a uno: {summary}")
    paired.show(3, truncate=False)
    return paired, summary


# ==============================================================================
# PASO 3: Evaluar las tres estimaciones con el mismo código
# QUÉ: Guardar predicciones alineadas, tabla comparativa, calibración y cobertura.
# POR QUÉ: Los recuentos y el Brier permiten interpretar cambios pequeños en PR-AUC.
# ==============================================================================
def save_comparison(paired, summary, threshold, directory, panel_path):
    results = {"panel": path_label(panel_path), "modelo": "LR_METEO", "algoritmo": "Logistic Regression",
               "anios_entrenamiento": list(range(2019, 2025)), "validacion": 2025,
               "reserva_final": 2026, "umbral": threshold, "validacion_2025": summary,
               "features": ["distrito", "hora", "dia_semana", "mes", *BOUNDS],
               "parametros": {"regParam": 0.001, "maxIter": 50},
               "alcance": "Retrospectivo: meteorología observada durante la hora objetivo; no anticipa esa hora.",
               "explicaciones": metric_definitions()}
    table = ["| Modelo | PR-AUC | Brier | Precision | Recall | F1 | VP | FP |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name in MODELS:
        scores = evaluate(paired, name)
        results[name] = scores
        matrix = scores["matriz_confusion"]
        table.append(f"| {name} | {scores['pr_auc']:.6f} | {scores['brier']:.6f} | "
                     f"{scores['precision']:.4%} | {scores['recall']:.4%} | {scores['f1']:.6f} | "
                     f"{matrix['tp']} | {matrix['fp']} |")
    results["resumen_validacion"] = model_summary({name: results[name] for name in MODELS}, "meteorologica")
    paired.write.parquet(str(directory / "predicciones_2025"))
    write_table_csv(paired, directory / "predicciones_2025.csv")
    (directory / "metricas.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report_csv(directory / "metricas.json")
    (directory / "comparacion.md").write_text("\n".join(table) + "\n", encoding="utf-8")
    print("\n".join(table))


# ==============================================================================
# PASO 4: Ajustar con el pasado y evaluar el modelo recargado
# QUÉ: Incorporar solo cuatro magnitudes y sus indicadores al pipeline base.
# POR QUÉ: Mantener algoritmo, regularización y umbral aísla el cambio de entradas.
# ==============================================================================
def run(spark, panel_path, baseline_dir, output):
    if output.exists():
        raise FileExistsError(f"La salida ya existe: {output}")
    train, valid = split_panel(spark.read.parquet(str(panel_path)), BOUNDS)
    threshold = json.loads((baseline_dir / "metricas.json").read_text())["umbral"]
    if threshold != inspect_split(train, "Entrenamiento 2019–2024"):
        raise ValueError("El umbral de fase 2 difiere de la prevalencia de entrenamiento.")
    stages, numeric = weather_stages()
    model = fit_model(train, threshold, stages, numeric)
    baseline = spark.read.parquet(str(baseline_dir / "predicciones_2025"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".meteorologia-", dir=output.parent) as tmp:
        directory = Path(tmp) / "resultado"
        path = str(directory / "modelo")
        model.write().save(path)
        paired, summary = paired_predictions(PipelineModel.load(path), valid, baseline, threshold)
        try:
            save_comparison(paired, summary, threshold, directory, panel_path)
        finally:
            paired.unpersist()
        directory.rename(output)


# ==============================================================================
# PASO 5: Ejecutar el experimento retrospectivo
# QUÉ: Abrir las salidas de las fases anteriores con la zona horaria del panel.
# POR QUÉ: Europe/Madrid conserva las convenciones de calendario del modelo base.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, default=PROCESSED / "02-panel_distrito_hora")
    parser.add_argument("--baseline", type=Path, default=PROCESSED / "03.1-ayuntamiento_lr_calendario")
    parser.add_argument("--output", type=Path, default=PROCESSED / "04.1-modelo_meteorologico")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"La salida ya existe: {args.output}. Usa --output con otra ruta.")
    print(f"Inicio LR_METEO: salida {args.output}", flush=True)
    spark = (SparkSession.builder.master("local[2]").appName("MeteorologiaRetrospectiva")
             .config("spark.sql.session.timeZone", "Europe/Madrid")
             .config("spark.sql.shuffle.partitions", "8").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        run(spark, args.panel, args.baseline, args.output)
        register(args.output, args.panel)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
