"""Variables de Poisson A calculadas solo con horas anteriores y cierres publicados."""
from datetime import datetime, timedelta
import hashlib
import json
from zoneinfo import ZoneInfo

from pyspark.ml import PipelineModel
from pyspark.ml.regression import GeneralizedLinearRegressionModel
from pyspark.sql import functions as F

from count_calendar import holidays
from count_panels import CALENDAR, FIRST_DAY, HOURLY_HISTORY, NUM_DISTRICTS

ZONE = ZoneInfo("Europe/Madrid")
HISTORY_DAYS = 35
NUMERIC = [*CALENDAR, *HOURLY_HISTORY]
SCHEMA = ("hora long, cod_distrito int, hora_semana int, mes int, festivo int, "
          "vispera_festivo int, anios_desde_2019 double, " +
          ", ".join(f"{name} double" for name in HOURLY_HISTORY) + ", historial_hasta long")


# ==============================================================================
# PASO 1: Validar una semilla completa y estrictamente anterior al día reproducido
# QUÉ: Exigir una casilla por distrito e instante durante 35 días físicos.
# POR QUÉ: 28 días locales pueden necesitar más horas en el cambio de marzo;
# una ausencia en la semilla no debe interpretarse silenciosamente como cero.
# ==============================================================================
def validate_seed(rows, first, districts):
    keys = {(r["cod_distrito"], r["hora"]) for r in rows}
    expected = {(d, h) for d in districts
                for h in range(first - HISTORY_DAYS * 86400, first, 3600)}
    if len(keys) != len(rows) or keys != expected:
        raise ValueError("El historial inicial debe ser completo, único y anterior al día.")
    if any(r["num_accidentes"] is None or r["num_accidentes"] < 0 for r in rows):
        raise ValueError("El historial contiene recuentos inválidos.")


# ==============================================================================
# PASO 2: Congelar el historial inicial y verificarlo al recuperar la ejecución
# QUÉ: Leer como máximo 35 × 24 × 21 casillas previas y guardar su huella.
# POR QUÉ: La semilla representa datos ya conocidos, nunca el día que predecimos.
# Los reinicios usan la misma copia aunque cambien las fuentes del proyecto.
# ==============================================================================
def prepare_history(spark, root, panel_path, first, districts):
    from replay_stream import save_json
    path = root / "historial" / "inicial.json"
    fingerprint = path.with_suffix(".sha256")
    if not path.exists():
        panel = spark.read.parquet(str(panel_path))
        frame = panel.select("cod_distrito", F.unix_seconds("fecha_hora").alias("hora"), "num_accidentes")
        frame = frame.filter(F.col("hora").between(first - HISTORY_DAYS * 86400, first - 3600))
        frame = frame.orderBy("hora", "cod_distrito")
        frame.printSchema()
        rows = [r.asDict() for r in frame.limit(HISTORY_DAYS * 24 * len(districts) + 1).collect()]
        validate_seed(rows, first, districts)
        save_json(path, rows)
        fingerprint.write_text(hashlib.sha256(path.read_bytes()).hexdigest(), encoding="utf-8")
    if not fingerprint.exists() or fingerprint.read_text() != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError("El historial inicial fue modificado o está incompleto.")
    rows = json.loads(path.read_text())
    validate_seed(rows, first, districts)
    print(f"Historial inicial: {len(rows)} casillas; último instante {first - 3600}.", flush=True)


# ==============================================================================
# PASO 3: Incorporar únicamente los cierres que preceden a la predicción
# QUÉ: Reunir la semilla y los resultados publicados antes del instante objetivo.
# POR QUÉ: Releer cierres confirmados hace recuperable el historial sin consultar
# los accidentes presentes o futuros del panel durante la emisión.
# ==============================================================================
def known_history(root, hour):
    rows = json.loads((root / "historial" / "inicial.json").read_text())
    for path in sorted((root / "cerradas").glob("*.json")):
        if int(path.stem) < hour:
            rows.extend(json.loads(path.read_text()))
    history = {}
    for row in rows:
        key = (row["cod_distrito"], row["hora"])
        if row["hora"] >= hour or key in history:
            raise ValueError("El historial contiene una hora futura o una clave repetida.")
        history[key] = float(row["num_accidentes"])
    return history


# ==============================================================================
# PASO 4: Reproducir retardos y ventanas del entrenamiento de Poisson
# QUÉ: Calcular los mismos siete predictores de historial que hourly_history.
# POR QUÉ: No se puede cambiar la definición de features al pasar a inferencia;
# las ventanas físicas y las de misma hora local son diferentes en cambios DST.
# ==============================================================================
def history_features(history, district, hour, districts):
    previous = sorted((h, n) for (d, h), n in history.items() if d == district and h < hour)
    local_hour = datetime.fromtimestamp(hour, ZONE).hour
    same = [n for h, n in previous if datetime.fromtimestamp(h, ZONE).hour == local_hour][-28:]
    if len(same) != 28:
        raise ValueError("Faltan 28 observaciones anteriores de la misma hora local.")
    get = lambda offset: history[district, hour - offset * 3600]
    try:
        city = sum(history[d, hour - offset * 3600] for d in districts for offset in range(1, 25))
        return {"lag_1h": get(1), "lag_24h": get(24), "lag_168h": get(168),
                "media_mismo_hora_4s": sum(get(n * 168) for n in range(1, 5)) / 4,
                "media_24h": sum(get(n) for n in range(1, 25)) / 24,
                "media_28d_hora": sum(same) / 28,
                "ciudad_24h": city / 24 / NUM_DISTRICTS}
    except KeyError as error:
        raise ValueError(f"Falta una casilla histórica necesaria: {error}") from error


# ==============================================================================
# PASO 5: Preparar los mensajes predictivos con calendario e historial anterior
# QUÉ: Derivar calendario local y añadir el último instante conocido a la salida.
# POR QUÉ: Permite auditar que toda información del accidente termina antes de t.
# ==============================================================================
def calendar_messages(root, hour, districts):
    history = known_history(root, hour)
    moment = datetime.fromtimestamp(hour, ZONE)
    day = moment.date()
    festive = set(holidays([day.year, (day + timedelta(days=1)).year]))
    base = {"hora": hour, "hora_semana": (moment.isoweekday() - 1) * 24 + moment.hour,
            "mes": moment.month, "festivo": int(day in festive),
            "vispera_festivo": int(day + timedelta(days=1) in festive),
            "anios_desde_2019": (day - FIRST_DAY).days / 365.25,
            "historial_hasta": hour - 3600}
    messages = []
    for district in districts:
        features = history_features(history, district, hour, districts)
        messages.append({**base, "cod_distrito": district, **features})
    return messages


# ==============================================================================
# PASO 6: Cargar el pipeline exacto y transformar sin ajustar nada en el flujo
# QUÉ: Validar Poisson/log y sus entradas, predecir λ y convertirlo a P(≥1).
# POR QUÉ: El flujo usa el modelo guardado; no reentrena ni usa clima de t.
# ==============================================================================
def forecast_poisson(calendar, artifact, threshold):
    model = PipelineModel.load(str(artifact / "modelo"))
    estimator = model.stages[-1]
    expected = ["cod_distrito_oh", "hora_semana_oh", "mes_oh", *NUMERIC]
    if (not isinstance(estimator, GeneralizedLinearRegressionModel)
            or estimator.getFamily() != "poisson" or estimator.getLink() != "log"
            or model.stages[-2].getInputCols() != expected):
        raise ValueError("Se requiere el pipeline horario Poisson A con sus variables originales.")
    calendar.printSchema()
    scored = model.transform(calendar)
    scored = scored.withColumn("recuento_esperado", F.greatest(F.col("prediccion"), F.lit(0.0)))
    scored = scored.withColumn("probabilidad", 1 - F.exp(-F.col("recuento_esperado")))
    scored = scored.withColumn("prediccion", (F.col("probabilidad") > threshold).cast("int"))
    return scored.select("hora", "cod_distrito", "recuento_esperado", "probabilidad", "prediccion",
                         "historial_hasta", F.lit("GLM_CONTEO_A").alias("modelo"),
                         F.col("hora").alias("emision"))
