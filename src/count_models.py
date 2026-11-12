"""Compara modelos de Spark ML para predecir accidentes diarios por distrito.

Periodos: entrenamiento hasta 2025-08 (sin marzo 2020 - junio 2021, COVID),
validación 2025-09 a 2026-02 para elegir hiperparámetros, y los últimos 6 meses
(2026-03 a 2026-08) reservados para el flujo (streaming) y la evaluación final.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date
from itertools import product
from pathlib import Path

from pyspark.ml import Pipeline
from pyspark.ml.feature import OneHotEncoder, VectorAssembler
from pyspark.ml.regression import (DecisionTreeRegressor, GBTRegressor, GeneralizedLinearRegression,
                                   LinearRegression, RandomForestRegressor)
from pyspark.sql import DataFrame, SparkSession, functions as F

from count_features import CALENDAR_FEATURES, LAG_FEATURES, add_features, daily_counts

ROOT = Path(__file__).resolve().parents[1]
TRAIN_END, VALID_END, STREAM_END = date(2025, 8, 31), date(2026, 2, 28), date(2026, 8, 31)
COVID = (date(2020, 3, 1), date(2021, 6, 30))
BASELINES = {"Ingenuo: mismo día semana anterior": "lag_7",
             "Media 4 mismos días de semana": "media_mismo_dia_4s",
             "Media 28 días": "media_28"}
NUMERIC = ["festivo", "vispera_festivo", "anios_desde_2019"] + LAG_FEATURES


def linear_stages(estimator):
    """One-hot district, weekday and month for linear models."""
    cats = ["cod_distrito", "dia_semana", "mes"]
    enc = OneHotEncoder(inputCols=cats, outputCols=[f"{c}_oh" for c in cats], dropLast=True)
    asm = VectorAssembler(inputCols=[f"{c}_oh" for c in cats] + NUMERIC, outputCol="features")
    return [enc, asm, estimator]


def tree_stages(estimator):
    asm = VectorAssembler(inputCols=["cod_distrito", "dia_semana", "mes"] + NUMERIC, outputCol="features")
    return [asm, estimator]


def model_grid():
    lbl = dict(labelCol="accidentes", featuresCol="features", predictionCol="prediccion")
    yield "Regresión lineal", [{}], lambda p: linear_stages(LinearRegression(**lbl, regParam=0.0))
    yield "GLM Poisson", [{"regParam": r} for r in (0.0, 0.01)], \
        lambda p: linear_stages(GeneralizedLinearRegression(**lbl, family="poisson", link="log", maxIter=50, **p))
    yield "Árbol de decisión", [{"maxDepth": d} for d in (6, 10)], \
        lambda p: tree_stages(DecisionTreeRegressor(**lbl, maxBins=32, seed=1, **p))
    yield "Random forest", [{"numTrees": n, "maxDepth": d} for n, d in product((50, 100), (8, 12))], \
        lambda p: tree_stages(RandomForestRegressor(**lbl, seed=1, **p))
    yield "Gradient boosted trees", [{"maxIter": n, "maxDepth": d} for n, d in product((50, 100), (4, 6))], \
        lambda p: tree_stages(GBTRegressor(**lbl, seed=1, stepSize=0.1, **p))


def metrics(pred: DataFrame) -> dict:
    """District-day MAE/RMSE and city-day MAE (sum over districts)."""
    p = pred.withColumn("prediccion", F.greatest(F.col("prediccion"), F.lit(0.0)))
    e = p.select(F.avg(F.abs(F.col("prediccion") - F.col("accidentes"))).alias("mae"),
                 F.sqrt(F.avg((F.col("prediccion") - F.col("accidentes")) ** 2)).alias("rmse")).first()
    city = p.groupBy("fecha").agg(F.sum("prediccion").alias("p"), F.sum("accidentes").alias("y"))
    c = city.select(F.avg(F.abs(F.col("p") - F.col("y"))).alias("mae"),
                    F.avg(F.abs(F.col("p") - F.col("y")) / F.col("y")).alias("mape")).first()
    return {"mae_distrito_dia": round(e.mae, 4), "rmse_distrito_dia": round(e.rmse, 4),
            "mae_ciudad_dia": round(c.mae, 2), "mape_ciudad_dia": round(c.mape, 4)}


def city_series(pred: DataFrame, name: str) -> DataFrame:
    return (pred.withColumn("prediccion", F.greatest(F.col("prediccion"), F.lit(0.0)))
            .groupBy("fecha").agg(F.sum("prediccion").alias(name)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accidents", type=Path, default=ROOT / "data" / "processed" / "accidentes.parquet")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "modelos" / "conteos")
    parser.add_argument("--model-dir", type=Path, default=ROOT / "models" / "conteos")
    args = parser.parse_args()
    if args.out.exists() or args.model_dir.exists():
        raise SystemExit(f"Ya existe {args.out} o {args.model_dir}; elige otras rutas para no sobrescribir.")
    spark = (SparkSession.builder.appName("ModelosConteoAccidentes").master("local[4]")
             .config("spark.sql.shuffle.partitions", "8").config("spark.driver.memory", "4g").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        data = add_features(daily_counts(spark.read.parquet(str(args.accidents)), spark, STREAM_END), spark).cache()
        in_covid = F.col("fecha").between(F.lit(COVID[0]), F.lit(COVID[1]))
        train = data.filter((F.col("fecha") <= F.lit(TRAIN_END)) & ~in_covid).cache()
        valid = data.filter(F.col("fecha").between(F.lit(date(2025, 9, 1)), F.lit(VALID_END))).cache()
        stream = data.filter(F.col("fecha").between(F.lit(date(2026, 3, 1)), F.lit(STREAM_END))).cache()
        sizes = {"entrenamiento": train.count(), "validacion": valid.count(), "flujo": stream.count()}
        print(f"Filas distrito-día: {sizes}", flush=True)

        results, series_valid, series_stream = {}, [], []
        for name, col in BASELINES.items():
            pv, ps = (d.withColumn("prediccion", F.col(col).cast("double")) for d in (valid, stream))
            results[name] = {"tipo": "referencia", "validacion": metrics(pv), "flujo": metrics(ps)}
            series_stream.append(city_series(ps, name))
            print(f"{name}: {results[name]['validacion']}", flush=True)

        best_name, best_mae, best_model = None, float("inf"), None
        train_valid = train.unionByName(valid).cache()
        for name, grid, build in model_grid():
            tried = []
            for params in grid:
                t0 = time.time()
                m = Pipeline(stages=build(params)).fit(train)
                tried.append((metrics(m.transform(valid)), params, round(time.time() - t0, 1)))
            val, params, secs = min(tried, key=lambda t: t[0]["mae_distrito_dia"])
            # Refit with the chosen parameters on train + validation before the stream period.
            final = Pipeline(stages=build(params)).fit(train_valid)
            ps = final.transform(stream)
            results[name] = {"tipo": "ML", "parametros": params, "segundos_entrenamiento": secs,
                             "probados": [{"parametros": p, **v} for v, p, _ in tried],
                             "validacion": val, "flujo": metrics(ps)}
            series_stream.append(city_series(ps, name))
            print(f"{name} {params}: validación {val} | flujo {results[name]['flujo']}", flush=True)
            if val["mae_distrito_dia"] < best_mae:
                best_name, best_mae, best_model = name, val["mae_distrito_dia"], final
            if name in ("Random forest", "Gradient boosted trees"):
                imp = final.stages[-1].featureImportances
                cols = final.stages[0].getInputCols()
                results[name]["importancia"] = dict(sorted(((c, round(float(imp[i]), 4)) for i, c in enumerate(cols)),
                                                           key=lambda kv: -kv[1]))

        args.out.mkdir(parents=True)
        best_model.save(str(args.model_dir / "mejor_modelo"))
        observed = stream.groupBy("fecha").agg(F.sum("accidentes").alias("observado"))
        for s in series_stream:
            observed = observed.join(s, "fecha")
        observed.orderBy("fecha").toPandas().round(2).to_csv(args.out / "flujo_ciudad_diario.csv", index=False)
        summary = {"periodos": {"entrenamiento": f"2019-01-29 a {TRAIN_END} sin {COVID[0]} a {COVID[1]}",
                                "validacion": f"2025-09-01 a {VALID_END}", "flujo": f"2026-03-01 a {STREAM_END}"},
                   "filas": sizes, "variables": ["cod_distrito", "dia_semana", "mes"] + NUMERIC,
                   "mejor_por_validacion": best_name, "modelo_guardado": str(args.model_dir / "mejor_modelo"),
                   "resultados": results}
        (args.out / "metricas.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Mejor en validación: {best_name}. Resultados en {args.out}", flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
