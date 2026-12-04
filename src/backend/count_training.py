"""Entrenamiento compartido de los modelos de recuento diarios y horarios.

Se predice el número de accidentes (no solo si hay alguno). Entrenamiento
2019–2024 sin el periodo COVID, validación 2025 para elegir hiperparámetros y
2026 como evaluación final, sin usarlo para elegir nada. En los modelos horarios,
la tasa predicha λ se convierte en P(≥1 accidente) = 1 − e^(−λ) para comparar con
los clasificadores del equipo con las mismas métricas y el mismo umbral.
"""
import json
import time
from datetime import date
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import Imputer, OneHotEncoder, VectorAssembler
from pyspark.ml.regression import (DecisionTreeRegressor, GBTRegressor, GeneralizedLinearRegression,
                                   LinearRegression, RandomForestRegressor)
from pyspark.sql import functions as F

from baseline_metrics import evaluate
from baseline_report import metric_definitions
from output_formats import report_csv, write_table_csv
from training_comparison import path_label, register

TRAIN_YEARS, VALID_YEAR, TEST_YEAR = (2019, 2024), 2025, 2026
COVID = (date(2020, 3, 1), date(2021, 6, 30))
MIN_RATE = 1e-3
LABEL = "accidentes"
MODEL_CODES = {"Regresión lineal": "LR", "GLM Poisson": "GLM", "Árbol de decisión": "DT",
               "Random forest": "RF", "Gradient boosted trees": "GBT"}
DAILY_BASELINES = {"Ingenuo: mismo día semana anterior": "lag_7",
                   "Media 4 mismos días de semana": "media_mismo_dia_4s", "Media 28 días": "media_28"}
HOURLY_BASELINES = {"Ingenuo: misma hora semana anterior": "lag_168h",
                    "Media 4 mismas horas de semana": "media_mismo_hora_4s",
                    "Media 28 días misma hora": "media_28d_hora"}


# ==============================================================================
# PASO 1: Separar entrenamiento, validación y evaluación final por años
# QUÉ: 2019–2024 sin marzo 2020–junio 2021, 2025 y 2026 en tres tablas.
# POR QUÉ: Un corte cronológico evita usar el futuro; el periodo COVID tuvo una
# movilidad excepcional que el modelo no debe tomar como patrón normal.
# ==============================================================================
def split_years(frame):
    covid = F.col("fecha").between(F.lit(COVID[0]), F.lit(COVID[1]))
    train = frame.filter(F.col("anio").between(*TRAIN_YEARS) & ~covid).cache()
    valid = frame.filter(F.col("anio") == VALID_YEAR).cache()
    test = frame.filter(F.col("anio") == TEST_YEAR).cache()
    sizes = {}
    for name, part in (("entrenamiento", train), ("validacion", valid), ("evaluacion_2026", test)):
        row = part.agg(F.count("*").alias("filas"), F.sum(LABEL).alias("accidentes")).first()
        if not row.filas:
            raise ValueError(f"No hay filas de {name}.")
        sizes[name] = {"filas": row.filas, "accidentes": int(row.accidentes)}
    print(f"Particiones: {json.dumps(sizes)}", flush=True)
    return train, valid, test, sizes


# ==============================================================================
# PASO 2: Construir las etapas de variables de un modelo
# QUÉ: Imputar la meteorología con la mediana y codificar categorías si es lineal.
# POR QUÉ: El Imputer se ajusta solo con entrenamiento (no hay fuga); un modelo
# lineal necesita one-hot porque el código de un distrito no es una distancia.
# ==============================================================================
def feature_stages(estimator, linear, spec):
    imputed = [f"{col}_imp" for col in spec["imputar"]]
    stages = [Imputer(inputCols=spec["imputar"], outputCols=imputed, strategy="median")] if spec["imputar"] else []
    numeric = [*spec["numericas"], *imputed, *spec["indicadores"]]
    if linear:
        cats = spec["categorias_lineales"]
        encoded = [f"{col}_oh" for col in cats]
        stages.append(OneHotEncoder(inputCols=cats, outputCols=encoded, dropLast=True))
        stages.append(VectorAssembler(inputCols=[*encoded, *numeric], outputCol="features"))
    else:
        stages.append(VectorAssembler(inputCols=[*spec["categorias_arboles"], *numeric], outputCol="features"))
    return [*stages, estimator]


# ==============================================================================
# PASO 3: Definir los cinco modelos y sus hiperparámetros a probar
# QUÉ: Regresión lineal, GLM de Poisson, árbol, random forest y GBT.
# POR QUÉ: Probar pocas combinaciones razonables limita el coste local; la
# semilla fija hace que árboles y bosques den lo mismo en cada ejecución.
# ==============================================================================
def model_grid(spec):
    cols = dict(labelCol=LABEL, featuresCol="features", predictionCol="prediccion")
    linear = lambda est: feature_stages(est, True, spec)
    tree = lambda est: feature_stages(est, False, spec)
    yield "Regresión lineal", [{}], lambda p: linear(LinearRegression(**cols, regParam=0.0))
    yield "GLM Poisson", [{"regParam": r} for r in (0.0, 0.01)], lambda p: linear(
        GeneralizedLinearRegression(**cols, family="poisson", link="log", maxIter=50, **p))
    yield "Árbol de decisión", [{"maxDepth": d} for d in (6, 10)], lambda p: tree(
        DecisionTreeRegressor(**cols, maxBins=32, seed=1, **p))
    yield "Random forest", [{"numTrees": n, "maxDepth": d} for n, d in product((50, 100), (8, 12))], \
        lambda p: tree(RandomForestRegressor(**cols, seed=1, **p))
    yield "Gradient boosted trees", [{"maxIter": n, "maxDepth": d} for n, d in product((50, 100), (4, 6))], \
        lambda p: tree(GBTRegressor(**cols, seed=1, stepSize=0.1, **p))


# ==============================================================================
# PASO 4: Medir el error de los recuentos
# QUÉ: Devianza de Poisson, MAE y RMSE por fila, y MAE de las sumas de ciudad.
# POR QUÉ: Con muchas horas a cero, el MAE premia predecir siempre 0; la devianza
# premia acertar la tasa. Las predicciones negativas se recortan a 0.
# ==============================================================================
def count_metrics(pred, unit, time_key):
    p = pred.withColumn("prediccion", F.greatest(F.col("prediccion"), F.lit(0.0)))
    mu, y = F.greatest(F.col("prediccion"), F.lit(MIN_RATE)), F.col(LABEL)
    deviance = 2 * (F.when(y > 0, y * F.log(y / mu)).otherwise(F.lit(0.0)) - (y - mu))
    row = p.agg(F.avg(deviance).alias("dev"), F.avg(F.abs(F.col("prediccion") - y)).alias("mae"),
                F.sqrt(F.avg((F.col("prediccion") - y) ** 2)).alias("rmse")).first()
    result = {f"devianza_distrito_{unit}": round(row.dev, 5), f"mae_distrito_{unit}": round(row.mae, 4),
              f"rmse_distrito_{unit}": round(row.rmse, 4)}
    city = p.groupBy(time_key).agg(F.sum("prediccion").alias("p"), F.sum(LABEL).alias("y"))
    result[f"mae_ciudad_{unit}"] = round(city.agg(F.avg(F.abs(F.col("p") - F.col("y")))).first()[0], 4)
    if unit == "hora":
        day = p.groupBy("cod_distrito", "fecha").agg(F.sum("prediccion").alias("p"), F.sum(LABEL).alias("y"))
        result["mae_distrito_dia"] = round(day.agg(F.avg(F.abs(F.col("p") - F.col("y")))).first()[0], 4)
        city_day = p.groupBy("fecha").agg(F.sum("prediccion").alias("p"), F.sum(LABEL).alias("y"))
        result["mae_ciudad_dia"] = round(city_day.agg(F.avg(F.abs(F.col("p") - F.col("y")))).first()[0], 2)
    return result


# ==============================================================================
# PASO 5: Convertir la tasa horaria en probabilidad y aplicar el umbral común
# QUÉ: P(≥1) = 1 − e^(−λ); se predice 1 si P supera la prevalencia de entrenamiento.
# POR QUÉ: Si los accidentes de una hora siguen una Poisson de media λ, esa es
# la probabilidad de al menos uno; así se comparan con PR-AUC y Brier del equipo.
# ==============================================================================
def binary_scores(pred, threshold):
    rate = F.greatest(F.col("prediccion"), F.lit(0.0))
    scored = pred.withColumn("probabilidad_conteo", 1 - F.exp(-rate))
    decision = (F.col("probabilidad_conteo") > threshold).cast("int")
    scored = scored.withColumn("prediccion_conteo", decision).select("label", "probabilidad_conteo",
                                                                     "prediccion_conteo")
    return evaluate(scored, "conteo")


# ==============================================================================
# PASO 6: Evaluar las referencias sin modelo
# QUÉ: Usar como predicción una media histórica ya calculada en el panel.
# POR QUÉ: Un modelo solo aporta si mejora a estas reglas sencillas, que se
# podrían aplicar sin entrenar nada.
# ==============================================================================
def evaluate_baselines(valid, test, baselines, setup):
    results = {}
    for name, column in baselines.items():
        pv, pt = (d.withColumn("prediccion", F.col(column).cast("double")) for d in (valid, test))
        results[name] = {"tipo": "referencia", "columna": column,
                         "validacion_2025": count_metrics(pv, setup["unidad"], setup["clave_tiempo"]),
                         "evaluacion_2026": count_metrics(pt, setup["unidad"], setup["clave_tiempo"])}
        print(f"{name}: {results[name]['validacion_2025']}", flush=True)
    return results


# ==============================================================================
# PASO 7: Ajustar un modelo con cada combinación y quedarse con la mejor
# QUÉ: Entrenar con 2019–2024, medir en 2025 y evaluar la elegida en 2026.
# POR QUÉ: 2026 no interviene en la elección, así su error es una estimación
# honesta del rendimiento con datos nuevos.
# ==============================================================================
def fit_family(name, grid, build, data, setup):
    train, valid, test = data
    tried = []
    for params in grid:
        start = time.time()
        model = Pipeline(stages=build(params)).fit(train)
        scores = count_metrics(model.transform(valid), setup["unidad"], setup["clave_tiempo"])
        tried.append((scores, params, round(time.time() - start, 1), model))
    scores, params, seconds, model = min(tried, key=lambda t: t[0][setup["seleccion"]])
    result = {"tipo": "ML", "parametros": params, "segundos_entrenamiento": seconds,
              "probados": [{"parametros": p, **s} for s, p, _, _ in tried], "validacion_2025": scores,
              "evaluacion_2026": count_metrics(model.transform(test), setup["unidad"], setup["clave_tiempo"])}
    if name in ("Random forest", "Gradient boosted trees"):
        weights = model.stages[-1].featureImportances
        inputs = model.stages[-2].getInputCols()
        ranked = sorted(((col, round(float(weights[i]), 4)) for i, col in enumerate(inputs)), key=lambda kv: -kv[1])
        result["importancia"] = dict(ranked)
    print(f"{name} {params}: validación {scores} | 2026 {result['evaluacion_2026']}", flush=True)
    return result, model


# ==============================================================================
# PASO 8: Recorrer los cinco modelos y guardar sus predicciones de 2025
# QUÉ: Ajustar cada familia, añadir su probabilidad binaria si es horaria y elegir la mejor.
# POR QUÉ: Guardar todas las predicciones permite revisar cualquier modelo sin
# volver a entrenar; la mejor se elige con la métrica de validación fijada.
# ==============================================================================
def train_models(data, setup, threshold):
    results, models, columns = {}, {}, []
    valid = data[1]
    for name, grid, build in model_grid(setup["variables"]):
        if setup.get("familias") and name not in setup["familias"]:
            continue
        result, model = fit_family(name, grid, build, data, setup)
        code = MODEL_CODES[name]
        pred = model.transform(valid)
        if threshold is not None:
            result["binaria_2025"] = binary_scores(pred, threshold)
        column = F.greatest(F.col("prediccion"), F.lit(0.0)).alias(f"prediccion_{code}")
        columns.append(pred.select(*setup["claves"], column))
        results[name], models[name] = result, model
    best = min((n for n in results), key=lambda n: results[n]["validacion_2025"][setup["seleccion"]])
    print(f"Mejor en validación ({setup['seleccion']}): {best}", flush=True)
    return results, models, best, columns


# ==============================================================================
# PASO 9: Reunir en una tabla las predicciones de 2025 de todos los modelos
# QUÉ: Unir por clave las referencias y las cinco predicciones de recuento.
# POR QUÉ: Una fila por casilla con todas las columnas permite comparar modelos
# sobre exactamente las mismas casillas de validación.
# ==============================================================================
def validation_table(valid, setup, columns):
    base = [F.col(col).cast("double").alias(f"referencia_{col}") for col in setup["referencias"].values()]
    extra = ["label"] if "label" in valid.columns else []
    table = valid.select(*setup["claves"], LABEL, *extra, *base)
    for frame in columns:
        table = table.join(frame, setup["claves"], "left")
    row = table.agg(F.count("*").alias("filas"), F.countDistinct(*setup["claves"]).alias("claves")).first()
    if row.filas != row.claves:
        raise ValueError(f"Las predicciones de 2025 repiten casillas: {row.asDict()}")
    table.show(3, truncate=False)
    return table


# ==============================================================================
# PASO 10: Resumir la ciudad por día en 2026 con el mejor modelo
# QUÉ: Sumar predicciones y accidentes observados de todos los distritos por día.
# POR QUÉ: El total diario de la ciudad es la cifra más fácil de interpretar y
# la que se compara en los informes del proyecto.
# ==============================================================================
def city_series(model, test, setup):
    pred = model.transform(test).withColumn("prediccion", F.greatest(F.col("prediccion"), F.lit(0.0)))
    reference = list(setup["referencias"].values())[-1]
    series = pred.groupBy("fecha").agg(F.sum(LABEL).alias("observado"),
                                       F.round(F.sum("prediccion"), 2).alias("prediccion_mejor_modelo"),
                                       F.round(F.sum(reference), 2).alias(f"referencia_{reference}"))
    return series.orderBy("fecha")


# ==============================================================================
# PASO 11: Escribir el informe de métricas con sus explicaciones
# QUÉ: Guardar periodos, variables, resultados de cada modelo y nombres registrables.
# POR QUÉ: El JSON es legible por la tabla comparativa y el CSV campo/valor por
# las personas; las definiciones evitan confundir error de recuento con PR-AUC.
# ==============================================================================
def metrics_report(setup, sizes, threshold, results, best):
    explanations = dict(metric_definitions())
    explanations["devianza"] = ("Devianza de Poisson media: error de la tasa predicha frente al recuento "
                                "observado; menor es mejor. Es la métrica de selección horaria.")
    explanations["mae"] = "MAE: diferencia media absoluta entre accidentes predichos y observados; menor es mejor."
    report = {"panel": setup["panel_etiqueta"], "paso": setup["paso"], "nivel": setup["nivel"],
              "meteorologia": setup["meteorologia"], "distrito": setup.get("distrito") or "todos",
              "entrenamiento": list(TRAIN_YEARS), "anios_entrenamiento": list(range(TRAIN_YEARS[0], TRAIN_YEARS[1] + 1)),
              "exclusion_covid": [str(COVID[0]), str(COVID[1])], "validacion": VALID_YEAR,
              "evaluacion_final": TEST_YEAR, "particiones": sizes, "variables": setup["variables"],
              "seleccion": setup["seleccion"], "mejor_por_validacion": best, "resultados": results,
              "explicaciones": explanations}
    if threshold is not None:
        report["umbral"] = threshold
        if setup.get("registrar"):
            report["modelos_conteo"] = {f"{MODEL_CODES[n]}_CONTEO_{setup['variante']}": r["binaria_2025"]
                                        for n, r in results.items() if r["tipo"] == "ML"}
    return report


# ==============================================================================
# PASO 12: Publicar un directorio completo de resultados
# QUÉ: Guardar el mejor modelo, comprobar su recarga y escribir predicciones e informe.
# POR QUÉ: Escribir primero en un directorio temporal evita dejar resultados a
# medias si algo falla; la recarga confirma que el modelo guardado es utilizable.
# ==============================================================================
def save_results(output, model, table, series, report, sample):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".conteo-", dir=output.parent) as tmp:
        staging = Path(tmp) / "resultado"
        model.write().save(str(staging / "modelo"))
        before = model.transform(sample).select("prediccion")
        after = PipelineModel.load(str(staging / "modelo")).transform(sample).select("prediccion")
        if before.exceptAll(after).count() or after.exceptAll(before).count():
            raise ValueError("La recarga cambió las predicciones de la muestra.")
        table.write.parquet(str(staging / "predicciones_2025"))
        write_table_csv(table, staging / "predicciones_2025.csv")
        write_table_csv(series, staging / "ciudad_diaria_2026.csv")
        path = staging / "metricas.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report_csv(path)
        staging.rename(output)
    print(f"Resultados guardados en {output}", flush=True)


# ==============================================================================
# PASO 13: Fijar el umbral binario con la prevalencia de 2019–2024
# QUÉ: Proporción de horas con algún accidente en todos los años de entrenamiento.
# POR QUÉ: Es la misma regla que el paso 03.1 (incluido el periodo COVID), así
# nuestras alertas usan exactamente el umbral de los clasificadores del equipo.
# ==============================================================================
def team_threshold(panel):
    rows = panel.filter(F.col("anio").between(*TRAIN_YEARS))
    threshold = rows.agg(F.avg("label")).first()[0]
    print(f"Umbral común (prevalencia 2019–2024): {threshold:.6f}", flush=True)
    return threshold


# ==============================================================================
# PASO 14: Ejecutar el experimento completo de un script numerado
# QUÉ: Separar años, evaluar referencias y modelos, publicar y registrar.
# POR QUÉ: Los seis scripts 03.5–04.10 comparten este flujo y solo cambian el
# panel (diario u horario) y la meteorología que reciben.
# ==============================================================================
def run_experiment(frame, setup, threshold, output, panel_path):
    if output.exists():
        raise FileExistsError(f"La salida ya existe: {output}")
    train, valid, test, sizes = split_years(frame)
    results = evaluate_baselines(valid, test, setup["referencias"], setup)
    trained, models, best, columns = train_models((train, valid, test), setup, threshold)
    results.update(trained)
    table = validation_table(valid, setup, columns)
    series = city_series(models[best], test, setup)
    report = metrics_report(setup, sizes, threshold, results, best)
    save_results(output, models[best], table, series, report, valid.limit(5).cache())
    if setup.get("registrar"):
        register(output, panel_path)
    for part in (train, valid, test):
        part.unpersist()
