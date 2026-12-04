"""Configura y lanza los experimentos de recuento de los pasos 03.5 a 04.10."""
import argparse
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

from count_panels import (CALENDAR, DAILY_HISTORY, FIRST_DAY, HOURLY_HISTORY, add_calendar, daily_counts,
                          daily_history, hourly_history, read_panel)
from count_training import DAILY_BASELINES, HOURLY_BASELINES, TRAIN_YEARS, run_experiment, team_threshold
from count_weather import (AEMET_NUMERIC, DAILY_FLAGS, DAILY_NUMERIC, HOURLY_FLAGS, HOURLY_NUMERIC,
                           add_hourly_weather, aemet_city_daily, daily_weather, municipal_city_daily)
from project_paths import AEMET, AYUNTAMIENTO
from training_comparison import path_label

ROOT = Path(__file__).resolve().parents[2]
PANEL = AYUNTAMIENTO / "02-panel_distrito_hora"
AEMET_DAILY = AEMET / "02-aemet_diario" / "meteorologia_distrito_dia"
LAST_DAY = "2026-08-31"
# Letra de la variante en la tabla comparativa: A sin meteorología, B/C municipal
# de la misma hora o la anterior, D/E AEMET del mismo día o el anterior.
VARIANTS = {(None, 0): "A", ("ayuntamiento", 0): "B", ("ayuntamiento", 1): "C",
            ("aemet", 0): "D", ("aemet", 1): "E"}


# ==============================================================================
# PASO 1: Describir las variables de cada nivel y fuente
# QUÉ: Elegir numéricas, categorías, columnas a imputar e indicadores.
# POR QUÉ: Un modelo lineal usa hora de la semana (día × hora) porque no puede
# construir esa interacción solo; los árboles reciben día y hora por separado.
# ==============================================================================
def feature_spec(level, source, district):
    one = district is not None
    if level == "diario":
        spec = {"numericas": [*CALENDAR, *DAILY_HISTORY], "categorias_arboles": ["cod_distrito", "dia_semana", "mes"]}
        spec["categorias_lineales"] = list(spec["categorias_arboles"])
    else:
        spec = {"numericas": [*CALENDAR, *HOURLY_HISTORY],
                "categorias_lineales": ["hora_semana", "mes"] if one else ["cod_distrito", "hora_semana", "mes"],
                "categorias_arboles": ["hora", "dia_semana", "mes"] if one else ["cod_distrito", "hora", "dia_semana", "mes"]}
    if level == "diario" and one:
        spec["categorias_lineales"].remove("cod_distrito")
        spec["categorias_arboles"].remove("cod_distrito")
    spec["imputar"], spec["indicadores"] = [], []
    if source == "aemet":
        spec["imputar"], spec["indicadores"] = list(AEMET_NUMERIC), list(DAILY_FLAGS)
    elif source == "ayuntamiento":
        daily = level == "diario"
        spec["imputar"] = list(DAILY_NUMERIC if daily else HOURLY_NUMERIC)
        spec["indicadores"] = list(DAILY_FLAGS if daily else HOURLY_FLAGS)
    return spec


# ==============================================================================
# PASO 2: Construir la tabla de modelado del nivel elegido
# QUÉ: Panel diario o horario con calendario e historial, opcionalmente de un distrito.
# POR QUÉ: El historial se calcula antes de filtrar el distrito para que la
# media de ciudad siga usando los 21 distritos.
# ==============================================================================
def model_frame(spark, level, district):
    panel = read_panel(spark, PANEL)
    if level == "diario":
        frame = daily_history(daily_counts(panel))
    else:
        frame = hourly_history(panel)
    frame = add_calendar(frame, spark)
    if district is not None:
        frame = frame.filter(F.col("cod_distrito") == district)
    return frame, panel


# ==============================================================================
# PASO 3: Añadir la meteorología de la fuente y el desfase pedidos
# QUÉ: Unir la tabla diaria (por fecha) o la horaria municipal (por distrito y hora).
# POR QUÉ: AEMET solo publica valores diarios, así que en el nivel horario se
# aplica el valor del día a todas sus horas.
# ==============================================================================
def add_weather(spark, frame, level, source, offset):
    if source is None:
        return frame
    if level == "horario" and source == "ayuntamiento":
        return add_hourly_weather(frame, spark, ROOT / "data", TRAIN_YEARS[1], offset)
    if source == "aemet":
        daily, numeric = aemet_city_daily(spark, AEMET_DAILY), AEMET_NUMERIC
    else:
        daily, numeric = municipal_city_daily(spark, ROOT / "data", ROOT / "config" / "districts.json"), DAILY_NUMERIC
    weather = daily_weather(daily, spark, FIRST_DAY, LAST_DAY, offset, numeric)
    return frame.join(weather, "fecha", "left")


# ==============================================================================
# PASO 4: Reunir la configuración que necesita el entrenamiento
# QUÉ: Claves, referencias, métrica de selección, descripción y registro.
# POR QUÉ: Solo los modelos horarios de los 21 distritos se registran en la
# tabla comparativa: un distrito-día casi siempre tiene algún accidente y un
# solo distrito evalúa otra población, así que su PR-AUC no sería comparable.
# ==============================================================================
def experiment_setup(step, level, source, offset, district):
    hourly = level == "horario"
    names = {None: "sin meteorología", "ayuntamiento": "red municipal", "aemet": "AEMET diario"}
    moment = ("misma hora" if hourly and source == "ayuntamiento" else "mismo día") if not offset else \
             ("hora anterior" if hourly and source == "ayuntamiento" else "día anterior")
    weather = names[source] if source is None else f"{names[source]}, {moment}"
    return {"paso": step, "nivel": level, "meteorologia": weather, "distrito": district,
            "variables": feature_spec(level, source, district),
            "claves": ["cod_distrito", "fecha_hora"] if hourly else ["cod_distrito", "fecha"],
            "referencias": HOURLY_BASELINES if hourly else DAILY_BASELINES,
            "unidad": "hora" if hourly else "dia", "clave_tiempo": "fecha_hora" if hourly else "fecha",
            "seleccion": "devianza_distrito_hora" if hourly else "mae_distrito_dia",
            "variante": VARIANTS[(source, offset if source else 0)],
            "registrar": hourly and district is None, "panel_etiqueta": path_label(PANEL)}


# ==============================================================================
# PASO 5: Leer argumentos, abrir Spark y ejecutar
# QUÉ: Resolver la salida por defecto, crear la sesión con Europe/Madrid y entrenar.
# POR QUÉ: La zona horaria del panel define el día local; la salida existente se
# rechaza para no mezclar ejecuciones distintas.
# ==============================================================================
def execute(step, name, level, source=None):
    parser = argparse.ArgumentParser(description=f"Paso {step}: recuento {level} ({source or 'sin meteorología'}).")
    if source:
        parser.add_argument("--desfase", type=int, choices=[0, 1], default=0,
                            help="0: misma hora o mismo día; 1: hora o día anterior.")
    parser.add_argument("--distrito", type=int, help="Entrenar y evaluar un solo distrito (1–21).")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--master", default="local[4]")
    parser.add_argument("--driver-memory", default="8g")
    parser.add_argument("--solo-poisson", action="store_true",
                        help="Ajustar solo la familia Poisson con su rejilla original.")
    args = parser.parse_args()
    offset = getattr(args, "desfase", 0)
    suffix = (f"-desfase_{offset}" if source else "") + (f"-distrito_{args.distrito}" if args.distrito else "")
    base = AEMET if source == "aemet" else AYUNTAMIENTO
    output = args.output or base / f"{step}-{name}{suffix}"
    if output.exists():
        parser.error(f"La salida ya existe: {output}. Usa --output con otra ruta.")
    spark = (SparkSession.builder.appName(f"Conteo{step}").master(args.master)
             .config("spark.driver.memory", args.driver_memory)
             .config("spark.sql.session.timeZone", "Europe/Madrid")
             .config("spark.sql.shuffle.partitions", "16").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        frame, panel = model_frame(spark, level, args.distrito)
        frame = add_weather(spark, frame, level, source, offset).cache()
        threshold = team_threshold(panel) if level == "horario" else None
        setup = experiment_setup(step, level, source, offset, args.distrito)
        if args.solo_poisson:
            setup["familias"] = ["GLM Poisson"]
        run_experiment(frame, setup, threshold, output, PANEL)
    finally:
        spark.stop()
