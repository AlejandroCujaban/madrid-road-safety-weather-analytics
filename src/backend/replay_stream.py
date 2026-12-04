"""Consumidores Structured Streaming y salidas por hora para el mapa y la evaluación."""
import json
import csv
from io import StringIO
from output_formats import report_fields

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from script_modules import load_script
from replay_poisson import SCHEMA as POISSON_SCHEMA, forecast_poisson

with_calendar = load_script("02.1-build_district_hour_panel").with_calendar
baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
FEATURES = baseline.FEATURES
PROCESSED = baseline.PROCESSED

ARTIFACT = PROCESSED / "03.4-ayuntamiento_gbt_calendario"
# Permite reanudar una demostración creada con la numeración anterior.
if not ARTIFACT.exists() and (PROCESSED / "04.4-gbt_a").exists():
    ARTIFACT = PROCESSED / "04.4-gbt_a"
GBT_ARTIFACT = ARTIFACT
POISSON_ARTIFACT = PROCESSED / "03.6-ayuntamiento_conteo_horario"
MODEL_NAME = "GBT-A"
CALENDAR = "hora long, cod_distrito int"
OBSERVED = CALENDAR + ", llegada long, tipo string, cantidad int"


# ==============================================================================
# PASO 1: Publicar documentos completos y hacer idempotente cada micro-lote
# QUÉ: Comparar una repetición con el contenido existente y publicar mediante rename.
# POR QUÉ: Spark puede repetir foreachBatch si cae después de escribir y antes del commit.
# ==============================================================================
def publish(path, content, replace=False):
    if path.exists() and not replace:
        if path.read_text() != content:
            raise ValueError(f"El archivo existente difiere de la reproducción: {path}")
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def save_json(path, value, replace=False):
    publish(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", replace)
    save_csv(path.with_suffix('.csv'), value, replace)


# ==============================================================================
# PASO 1.1: Publicar la vista CSV de cada micro-lote o informe
# QUÉ: Exportar filas horarias con cabecera e informes con campos y valores.
# POR QUÉ: La repetición de un lote debe conservar también su CSV de consulta.
# ==============================================================================
def save_csv(path, value, replace=False):
    stream = StringIO(newline='')
    if isinstance(value, list) and value:
        writer = csv.DictWriter(stream, fieldnames=sorted(value[0]), delimiter=';', lineterminator='\n')
        writer.writeheader()
        writer.writerows(value)
    else:
        writer = csv.writer(stream, delimiter=';', lineterminator='\n')
        writer.writerow(['campo', 'valor'])
        writer.writerows(report_fields(value))
    publish(path, stream.getvalue(), replace)


# ==============================================================================
# PASO 2: Transformar exclusivamente el calendario y validar el pipeline cargado
# QUÉ: Derivar las cuatro entradas enteras usando el calendario local de Madrid.
# POR QUÉ: El instante absoluto identifica la ventana incluso en los cambios de hora.
# ==============================================================================
def forecast(calendar):
    if MODEL_NAME == "GLM_CONTEO_A":
        threshold = json.loads((ARTIFACT / "metricas.json").read_text())["umbral"]
        return forecast_poisson(calendar, ARTIFACT, threshold)
    model = PipelineModel.load(str(ARTIFACT / "GBT_A"))
    threshold = json.loads((ARTIFACT / "metricas.json").read_text())["umbral"]
    calendar = with_calendar(calendar.withColumn("fecha_hora", F.timestamp_seconds("hora")))
    features = calendar.select("hora", *FEATURES)
    indexer, assembler, gbt = model.stages
    if (indexer.getInputCols() != FEATURES or assembler.getInputCols() != indexer.getOutputCols()
            or gbt.getFeaturesCol() != assembler.getOutputCol() or gbt.numFeatures != len(FEATURES)
            or any(dict(features.dtypes)[name] != "int" for name in FEATURES)
            or gbt.getThresholds() != [1 - threshold, threshold]):
        raise ValueError("Esquema o umbral incompatible con GBT-A.")
    features.printSchema()
    scores = model.transform(features).select("hora", "cod_distrito",
                                               vector_to_array("probability")[1].alias("probabilidad"))
    return scores.select("*", (F.col("probabilidad") > threshold).cast("int").alias("prediccion"),
                         F.lit("GBT-A").alias("modelo"), F.col("hora").alias("emision"))


# ==============================================================================
# PASO 3: Agregar sobre tiempo de evento dentro de la consulta continua
# QUÉ: Sumar grupos positivos y marcadores de cierre por distrito y ventana física.
# POR QUÉ: El marcador de cada distrito permite cerrar también las horas vacías.
# ==============================================================================
def aggregate(events):
    timed = events.withColumn("instante", F.timestamp_seconds("hora"))
    grouped = timed.groupBy(F.window("instante", "1 hour"), "cod_distrito")
    counts = grouped.agg(F.sum("cantidad").alias("num_accidentes"),
                         F.count_if(F.col("tipo") == "accidentes").alias("grupos"),
                         F.count_if(F.col("tipo") == "cierre").alias("cierres"),
                         F.min("llegada").alias("primera_llegada"), F.max("llegada").alias("revelacion"))
    return counts.select(F.unix_seconds("window.start").alias("hora"), "cod_distrito",
                         "num_accidentes", "grupos", "cierres", "primera_llegada", "revelacion")


# ==============================================================================
# PASO 4: Leer y verificar la pequeña salida de una hora
# QUÉ: Ordenar por distrito y recoger como máximo 22 resultados de un micro-lote.
# POR QUÉ: Cada archivo fuente representa una hora y debe cubrir el catálogo entero.
# ==============================================================================
def hour_rows(batch, districts):
    rows = [r.asDict() for r in batch.orderBy("cod_distrito").limit(len(districts) + 1).collect()]
    if rows and ([r["cod_distrito"] for r in rows] != districts or len({r["hora"] for r in rows}) != 1):
        raise ValueError("La ventana no contiene una fila por distrito y hora.")
    return rows


def snapshot(root, kind, rows, epoch):
    for row in rows:
        row["lote_" + kind] = epoch
    save_json(root / kind / f"{rows[0]['hora']}.json", rows)


# ==============================================================================
# PASO 5: Consolidar observaciones después de una emisión persistida
# QUÉ: Incorporar las predicciones y el acumulado de la hora cerrada anterior.
# POR QUÉ: El mapa y la evaluación deben leer una ventana entera y consistente.
# ==============================================================================
def consolidate(counts, forecasts, previous):
    result = []
    for obs, pred in zip(counts, forecasts, strict=True):
        code, hour = obs["cod_distrito"], obs["hora"]
        if (code != pred["cod_distrito"] or hour != pred["hora"] or obs["cierres"] != 1
                or obs["primera_llegada"] != obs["revelacion"] or obs["revelacion"] != hour + 3600
                or pred["emision"] != hour or obs["num_accidentes"] < 0
                or obs["grupos"] != int(obs["num_accidentes"] > 0)):
            raise ValueError("La observación no corresponde a una predicción anterior válida.")
        total = obs["num_accidentes"]
        label = int(total > 0)
        result.append({**pred, "num_accidentes": total, "acumulado": previous[code] + total,
                       "observado": label, "acierto": int(pred["prediccion"] == label),
                       "revelacion": obs["revelacion"], "eventos_accidentes": obs["grupos"],
                       "estado_ventana": "cerrada"})
    return result


# ==============================================================================
# PASO 6: Persistir cada resultado emitido por Spark
# QUÉ: Escribir un archivo pequeño por hora y fase bajo el identificador del lote.
# POR QUÉ: Un lector externo ve primero las predicciones y después el cierre.
# ==============================================================================
def start_queries(spark, root, districts, first):
    def write_forecast(batch, epoch):
        rows = hour_rows(batch, districts)
        if rows:
            snapshot(root, "predicciones", rows, epoch)

    def write_observed(batch, epoch):
        rows = hour_rows(batch, districts)
        if not rows:
            return
        hour = rows[0]["hora"]
        predictions = json.loads((root / "predicciones" / f"{hour}.json").read_text())
        previous = dict.fromkeys(districts, 0)
        if hour != first:
            last = json.loads((root / "cerradas" / f"{hour - 3600}.json").read_text())
            previous = {r["cod_distrito"]: r["acumulado"] for r in last}
        snapshot(root, "cerradas", consolidate(rows, predictions, previous), epoch)

    source = spark.readStream.option("maxFilesPerTrigger", 1).option("mode", "FAILFAST")
    schema = POISSON_SCHEMA if MODEL_NAME == "GLM_CONTEO_A" else CALENDAR
    calendar = source.schema(schema).json(str(root / "calendario"))
    events = source.schema(OBSERVED).json(str(root / "accidentes"))
    pred = forecast(calendar).writeStream.foreachBatch(write_forecast)
    obs = aggregate(events).writeStream.outputMode("update").foreachBatch(write_observed)
    q1 = pred.option("checkpointLocation", str(root / "checkpoint_calendario")).start()
    try:
        q2 = obs.option("checkpointLocation", str(root / "checkpoint_accidentes")).start()
    except Exception:
        q1.stop()
        raise
    return q1, q2
