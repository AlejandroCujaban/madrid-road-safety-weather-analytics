"""Meteorología de los modelos de recuento: diaria de ciudad y horaria por distrito.

Fuentes: estaciones municipales (data/meteorologia) y el diario AEMET por
distrito del paso 02.2. Las ausencias quedan nulas y se imputan dentro del
pipeline con la mediana de entrenamiento, junto a un indicador de disponibilidad.
"""
from pyspark.sql import Window, functions as F

from reading import read_csv
from stations import prepare_stations
from weather import transform_weather

MIN_HOURS = 20
RAIN_DAY_MM = 1.0
DRY_SPELL_DAYS = 7
MAX_DAYS_SINCE_RAIN = 30
RAIN_HOUR_MM = 0.1
DRY_SPELL_HOURS = 72
MAX_HOURS_SINCE_RAIN = 168
TOP_STATIONS = 3
TEMPERATURE, WIND, HUMIDITY, PRECIPITATION = 83, 81, 86, 89
HOURLY_MAGNITUDES = {89: "precipitacion_mm", 83: "temperatura", 81: "viento", 86: "humedad"}
# Recuadro de Madrid en ETRS89 UTM 30N para descartar coordenadas como 0.
X_RANGE, Y_RANGE = (420000, 470000), (4460000, 4500000)

DAILY_NUMERIC = ["precipitacion_mm", "horas_lluvia", "temperatura_media", "temperatura_max",
                 "viento_medio", "humedad_media"]
AEMET_NUMERIC = ["precipitacion_mm", "temperatura_media", "temperatura_max", "viento_medio", "humedad_media"]
DAILY_FLAGS = ["lluvia", "lluvia_tras_seca", "dias_desde_lluvia", "meteo_disponible"]
HOURLY_NUMERIC = ["precipitacion_mm", "lluvia_3h", "temperatura", "viento", "humedad"]
HOURLY_FLAGS = ["lluvia", "lluvia_tras_seca", "horas_desde_lluvia", "meteo_disponible"]
AEMET_COLUMNS = {"aemet_prec_diaria": "precipitacion_mm", "aemet_tmed_diaria": "temperatura_media",
                 "aemet_tmax_diaria": "temperatura_max", "aemet_velmedia_diaria": "viento_medio",
                 "aemet_hrmedia_diaria": "humedad_media"}


# ==============================================================================
# PASO 0: Convertir texto a número sin detener el proceso
# QUÉ: Cambiar la coma decimal por punto y usar try_cast a DOUBLE.
# POR QUÉ: Los CSV originales contienen errores de hoja de cálculo como
# «#¡VALOR!» en algunas coordenadas; un cast normal falla en modo ANSI y con
# try_cast esos valores quedan nulos y se descartan como cualquier ausencia.
# ==============================================================================
def to_number(column):
    return F.expr(f"try_cast(regexp_replace(`{column}`, ',', '.') AS DOUBLE)")


# ==============================================================================
# PASO 1: Resumir cada estación municipal por día
# QUÉ: Sumar o promediar las horas válidas sin conflicto de cada estación y magnitud.
# POR QUÉ: Una estación con menos de 20 horas válidas daría totales de lluvia
# demasiado bajos; esos días se descartan en lugar de contarlos como secos.
# ==============================================================================
def station_days(station_hour):
    usable = station_hour.filter(~F.col("conflicto"))
    # La hora h es el intervalo que termina en instante: H24 (00:00) pertenece al día anterior.
    day = F.to_date(F.col("instante") - F.expr("INTERVAL 1 HOUR"))
    days = usable.groupBy("estacion", day.alias("fecha"), "magnitud").agg(
        F.count("*").alias("horas"), F.sum("valor").alias("suma"), F.avg("valor").alias("media"),
        F.max("valor").alias("maximo"), F.sum((F.col("valor") > 0).cast("int")).alias("horas_positivas"))
    return days.filter(F.col("horas") >= MIN_HOURS)


# ==============================================================================
# PASO 2: Promediar las estaciones municipales de toda la ciudad
# QUÉ: Obtener una fila por día con lluvia, temperatura, viento y humedad medias.
# POR QUÉ: Muchos distritos no tienen estación; un valor de ciudad cubre todos
# los días y se aplica por igual a los 21 distritos.
# ==============================================================================
def municipal_city_daily(spark, data_dir, config):
    stations = prepare_stations(spark, str(data_dir / "estaciones" / "estaciones-metereologicas.csv"), config)
    raw = read_csv(spark, str(data_dir / "meteorologia" / "*.csv"))
    _, station_hour, _ = transform_weather(raw, stations)
    days = station_days(station_hour)
    by = lambda code, col: F.avg(F.when(F.col("magnitud") == code, F.col(col)))
    return days.groupBy("fecha").agg(
        by(PRECIPITATION, "suma").alias("precipitacion_mm"),
        by(PRECIPITATION, "horas_positivas").alias("horas_lluvia"),
        by(TEMPERATURE, "media").alias("temperatura_media"), by(TEMPERATURE, "maximo").alias("temperatura_max"),
        by(WIND, "media").alias("viento_medio"), by(HUMIDITY, "media").alias("humedad_media"))


# ==============================================================================
# PASO 3: Promediar el diario AEMET de los distritos con estación
# QUÉ: Leer la salida del paso 02.2 y calcular la media diaria de sus distritos.
# POR QUÉ: Así usamos las mismas observaciones AEMET que el resto del proyecto.
# La precipitación AEMET de la fecha D cubre de 07 UTC de D a 07 UTC de D+1.
# ==============================================================================
def aemet_city_daily(spark, path):
    aemet = spark.read.parquet(str(path)).withColumnRenamed("fecha_accidente", "fecha")
    averages = [F.avg(source).alias(target) for source, target in AEMET_COLUMNS.items()]
    daily = aemet.groupBy("fecha").agg(*averages, F.countDistinct("cod_distrito").alias("distritos_aemet"))
    daily.show(3, truncate=False)
    return daily.drop("distritos_aemet")


# ==============================================================================
# PASO 4: Completar los días y marcar lluvia y rachas secas
# QUÉ: Crear todas las fechas, el indicador de lluvia (≥1 mm) y los días sin llover.
# POR QUÉ: Los días sin dato quedan nulos (no se toman como 0 mm) y se marcan
# con meteo_disponible = 0; las rachas solo miran días anteriores al objetivo.
# ==============================================================================
def daily_rain_flags(daily, spark, first_day, last_day):
    days = spark.sql(f"SELECT explode(sequence(DATE'{first_day}', DATE'{last_day}')) AS fecha")
    order = Window.orderBy("fecha")
    frame = days.join(daily, "fecha", "left")
    frame = frame.withColumn("meteo_disponible", F.col("precipitacion_mm").isNotNull().cast("int"))
    rain = F.coalesce(F.col("precipitacion_mm"), F.lit(0.0)) >= RAIN_DAY_MM
    frame = frame.withColumn("lluvia", rain.cast("int"))
    last_rain = F.max(F.when(F.col("lluvia") == 1, F.col("fecha"))).over(order.rowsBetween(Window.unboundedPreceding, -1))
    frame = frame.withColumn("ultima_lluvia", last_rain)
    since = F.coalesce(F.datediff("fecha", "ultima_lluvia"), F.lit(MAX_DAYS_SINCE_RAIN))
    frame = frame.withColumn("dias_desde_lluvia", F.least(since, F.lit(MAX_DAYS_SINCE_RAIN)).cast("double"))
    after_dry = (F.col("lluvia") == 1) & (F.col("dias_desde_lluvia") >= DRY_SPELL_DAYS)
    return frame.withColumn("lluvia_tras_seca", after_dry.cast("int")).drop("ultima_lluvia")


# ==============================================================================
# PASO 5: Elegir la meteorología del mismo día o del día anterior
# QUÉ: Con desfase 1, el día t recibe los valores observados el día t-1.
# POR QUÉ: El mismo día equivale a un pronóstico perfecto; el día anterior es lo
# que realmente se conoce al cerrar el día, antes de predecir el siguiente.
# ==============================================================================
def shift_days(frame, columns, offset):
    if not offset:
        return frame
    order = Window.orderBy("fecha")
    shifted = frame.select("fecha", *[F.lag(col, offset).over(order).alias(col) for col in columns])
    return shifted.fillna(0, subset=["meteo_disponible"])


# ==============================================================================
# PASO 6: Preparar la tabla diaria completa de una fuente
# QUÉ: Encadenar marcas de lluvia, desfase y valores por defecto de los indicadores.
# POR QUÉ: Los indicadores binarios no se imputan: un día sin dato cuenta como no
# lluvioso y meteo_disponible = 0 avisa al modelo de que el valor es imputado.
# ==============================================================================
def daily_weather(daily, spark, first_day, last_day, offset, numeric):
    frame = daily_rain_flags(daily, spark, first_day, last_day)
    frame = shift_days(frame, [*numeric, *DAILY_FLAGS], offset)
    frame = frame.withColumn("dias_desde_lluvia",
                             F.coalesce("dias_desde_lluvia", F.lit(float(MAX_DAYS_SINCE_RAIN))))
    frame = frame.fillna(0, subset=["lluvia", "lluvia_tras_seca"])
    cover = frame.agg(F.avg("meteo_disponible")).first()[0]
    print(f"Meteorología diaria: {cover:.1%} de los días con dato (desfase {offset}).")
    return frame


# ==============================================================================
# PASO 7: Leer las horas válidas de cada estación municipal
# QUÉ: Desplegar H01–H24 y conservar solo valores validados sin duplicados contradictorios.
# POR QUÉ: La columna H{h+1} es el intervalo [h:00, h+1:00) de la hora local h;
# dos valores distintos para la misma hora no permiten saber cuál es correcto.
# ==============================================================================
def station_hours(raw):
    raw = raw.select(*[F.col(c).alias(c.lstrip("﻿")) for c in raw.columns])
    hourly = F.array(*[F.struct(F.lit(h - 1).alias("hora"), F.col(f"H{h:02d}").alias("valor"),
                                F.col(f"V{h:02d}").alias("validacion")) for h in range(1, 25)])
    day = F.to_date(F.concat_ws("-", "ANO", F.lpad("MES", 2, "0"), F.lpad("DIA", 2, "0")))
    obs = raw.select(F.col("ESTACION").cast("int").alias("estacion"), F.col("MAGNITUD").cast("int").alias("magnitud"),
                     day.alias("fecha"), F.explode(hourly).alias("h"))
    obs = obs.select("estacion", "magnitud", "fecha", "h.hora", F.col("h.valor").alias("texto"),
                     F.upper(F.trim("h.validacion")).alias("validacion"))
    obs = obs.withColumn("valor", to_number("texto")).drop("texto")
    valid = (F.col("magnitud").isin(list(HOURLY_MAGNITUDES)) & (F.col("validacion") == "V")
             & F.col("valor").isNotNull() & F.col("fecha").isNotNull())
    obs = obs.filter(valid)
    hours = obs.groupBy("estacion", "magnitud", "fecha", "hora").agg(
        F.countDistinct("valor").alias("n"), F.min("valor").alias("valor"))
    return hours.filter(F.col("n") == 1).drop("n")


# ==============================================================================
# PASO 8: Situar cada distrito y cada estación en el plano
# QUÉ: Mediana de las coordenadas de los accidentes de entrenamiento por distrito.
# POR QUÉ: La mediana resiste coordenadas erróneas; usar solo años de
# entrenamiento evita que la ubicación dependa de los accidentes evaluados.
# ==============================================================================
def district_locations(spark, data_dir, last_year):
    raw = read_csv(spark, str(data_dir / "accidentes" / "accidentes-*.csv"))
    raw = raw.select(*[F.col(c).alias(c.lstrip("﻿")) for c in raw.columns])
    # try_*: una fila con código, fecha o coordenada ilegible se descarta, no detiene Spark.
    raw = raw.select(F.expr("try_cast(cod_distrito AS INT)").alias("cod_distrito"),
                     F.expr("year(try_to_timestamp(fecha, 'dd/MM/yyyy'))").alias("anio"),
                     to_number("coordenada_x_utm").alias("x"), to_number("coordenada_y_utm").alias("y"))
    ok = F.col("x").between(*X_RANGE) & F.col("y").between(*Y_RANGE) & (F.col("anio") <= last_year)
    raw = raw.filter(ok & F.col("cod_distrito").isNotNull())
    return raw.groupBy("cod_distrito").agg(F.percentile_approx("x", 0.5).alias("dx"),
                                           F.percentile_approx("y", 0.5).alias("dy"))


def station_locations(spark, data_dir):
    stations = read_csv(spark, str(data_dir / "estaciones" / "estaciones-metereologicas.csv"))
    return stations.select(F.col("CÓDIGO_CORTO").cast("int").alias("estacion"),
                           to_number("COORDENADA_X_ETRS89").alias("sx"), to_number("COORDENADA_Y_ETRS89").alias("sy"))


# ==============================================================================
# PASO 9: Asignar a cada distrito sus tres estaciones más cercanas por magnitud
# QUÉ: Ordenar por distancia las estaciones que miden cada magnitud.
# POR QUÉ: Solo algunos distritos tienen estación propia; la más cercana con
# dato es la mejor aproximación, y las siguientes cubren sus huecos.
# ==============================================================================
def nearest_stations(districts, stations, hours):
    measuring = hours.select("estacion", "magnitud").distinct()
    pairs = districts.crossJoin(stations.join(measuring, "estacion"))
    distance = F.sqrt((F.col("dx") - F.col("sx")) ** 2 + (F.col("dy") - F.col("sy")) ** 2) / 1000
    pairs = pairs.withColumn("distancia_km", distance)
    rank = Window.partitionBy("cod_distrito", "magnitud").orderBy("distancia_km", "estacion")
    pairs = pairs.withColumn("rango", F.row_number().over(rank)).filter(F.col("rango") <= TOP_STATIONS)
    pairs.filter(F.col("rango") == 1).orderBy("cod_distrito", "magnitud").show(8, truncate=False)
    return pairs.select("cod_distrito", "magnitud", "estacion", "rango", "distancia_km")


# ==============================================================================
# PASO 10: Tomar el valor de la estación más cercana con dato en cada hora
# QUÉ: Elegir, por distrito, fecha, hora y magnitud, el valor de menor rango.
# POR QUÉ: Si la estación más cercana no midió esa hora, se usa la siguiente
# en lugar de dejar el hueco o mezclar estaciones lejanas en una media.
# ==============================================================================
def district_hourly_weather(hours, nearest):
    best = hours.join(F.broadcast(nearest), ["estacion", "magnitud"])
    best = best.groupBy("cod_distrito", "fecha", "hora", "magnitud").agg(F.min_by("valor", "rango").alias("valor"))
    columns = [F.max(F.when(F.col("magnitud") == code, F.col("valor"))).alias(name)
               for code, name in HOURLY_MAGNITUDES.items()]
    return best.groupBy("cod_distrito", "fecha", "hora").agg(*columns)


# ==============================================================================
# PASO 11: Marcar lluvia horaria, lluvia acumulada y horas sin llover
# QUÉ: Lluvia ≥0,1 mm, suma de 3 horas, horas desde la última lluvia y lluvia tras 72 h secas.
# POR QUÉ: La primera lluvia tras días secos deja la calzada más resbaladiza;
# las horas sin dato cuentan como secas para el contador y se marcan aparte.
# ==============================================================================
def hourly_rain_flags(frame):
    order = Window.partitionBy("cod_distrito").orderBy("fecha_hora")
    frame = frame.withColumn("indice", F.row_number().over(order))
    frame = frame.withColumn("meteo_disponible", F.col("precipitacion_mm").isNotNull().cast("int"))
    rain = F.coalesce(F.col("precipitacion_mm"), F.lit(0.0)) >= RAIN_HOUR_MM
    frame = frame.withColumn("lluvia", rain.cast("int"))
    frame = frame.withColumn("lluvia_3h", F.sum("precipitacion_mm").over(order.rowsBetween(-2, 0)))
    last = F.max(F.when(F.col("lluvia") == 1, F.col("indice"))).over(order.rowsBetween(Window.unboundedPreceding, -1))
    since = F.coalesce(F.col("indice") - last, F.lit(MAX_HOURS_SINCE_RAIN))
    frame = frame.withColumn("horas_desde_lluvia", F.least(since, F.lit(MAX_HOURS_SINCE_RAIN)).cast("double"))
    after_dry = (F.col("lluvia") == 1) & (F.col("horas_desde_lluvia") >= DRY_SPELL_HOURS)
    return frame.withColumn("lluvia_tras_seca", after_dry.cast("int")).drop("indice")


# ==============================================================================
# PASO 12: Usar la meteorología de la misma hora o de la hora anterior
# QUÉ: Con desfase 1, cada hora recibe los valores de la hora anterior del distrito.
# POR QUÉ: El retardo se hace sobre el instante absoluto, de modo que la hora
# previa es correcta también en los cambios de hora; la primera queda sin dato.
# ==============================================================================
def shift_hours(frame, offset):
    if not offset:
        return frame
    order = Window.partitionBy("cod_distrito").orderBy("fecha_hora")
    for col in [*HOURLY_NUMERIC, *HOURLY_FLAGS]:
        frame = frame.withColumn(col, F.lag(col, offset).over(order))
    frame = frame.fillna(0, subset=["meteo_disponible", "lluvia", "lluvia_tras_seca"])
    return frame.fillna(float(MAX_HOURS_SINCE_RAIN), subset=["horas_desde_lluvia"])


# ==============================================================================
# PASO 13: Unir la meteorología municipal al panel horario
# QUÉ: Calcular estaciones cercanas, unir por distrito y hora local y añadir marcas.
# POR QUÉ: Las dos horas repetidas de octubre reciben la misma medición, porque
# la fuente municipal solo distingue la hora local.
# ==============================================================================
def add_hourly_weather(panel, spark, data_dir, last_train_year, offset):
    raw = read_csv(spark, str(data_dir / "meteorologia" / "*.csv"))
    hours = station_hours(raw).cache()
    districts = district_locations(spark, data_dir, last_train_year)
    nearest = nearest_stations(districts, station_locations(spark, data_dir), hours)
    weather = district_hourly_weather(hours, nearest)
    frame = panel.join(weather, ["cod_distrito", "fecha", "hora"], "left")
    frame = shift_hours(hourly_rain_flags(frame), offset)
    cover = frame.agg(F.avg("meteo_disponible")).first()[0]
    print(f"Meteorología horaria: {cover:.1%} de las horas con dato (desfase {offset}).")
    return frame
