"""Paneles de recuento diario y horario a partir del panel distrito-hora del paso 02.1.

Cada variable de un día o una hora usa solo el calendario o recuentos anteriores,
de modo que también se podría calcular en un flujo que cierra periodos.
"""
from datetime import date

from pyspark.sql import Window, functions as F

from count_calendar import holidays

FIRST_DAY = date(2019, 1, 1)
WARMUP_DAYS = 28
NUM_DISTRICTS = 21
CALENDAR = ["festivo", "vispera_festivo", "anios_desde_2019"]
DAILY_HISTORY = ["lag_1", "lag_7", "media_7", "media_28", "media_mismo_dia_4s", "ciudad_media_7"]
HOURLY_HISTORY = ["lag_1h", "lag_24h", "lag_168h", "media_mismo_hora_4s", "media_24h",
                  "media_28d_hora", "ciudad_24h"]


# ==============================================================================
# PASO 1: Leer el panel distrito-hora y comprobar su clave
# QUÉ: Seleccionar recuento, etiqueta y calendario local, y derivar la fecha local.
# POR QUÉ: Reutilizar el panel validado del equipo garantiza que los modelos de
# recuento y los de clasificación ven exactamente los mismos accidentes y horas.
# ==============================================================================
def read_panel(spark, path):
    panel = spark.read.parquet(str(path))
    panel = panel.select("cod_distrito", "fecha_hora", F.col("hora_del_dia").alias("hora"),
                         "dia_semana", "mes", "anio", F.col("num_accidentes").alias("accidentes"), "label")
    # La sesión usa Europe/Madrid, así que to_date devuelve el día del calendario local.
    panel = panel.withColumn("fecha", F.to_date("fecha_hora"))
    panel.printSchema()
    row = panel.agg(F.count("*").alias("filas"), F.countDistinct("cod_distrito", "fecha_hora").alias("claves"),
                    F.countDistinct("cod_distrito").alias("distritos"),
                    F.sum("accidentes").alias("accidentes")).first()
    print(f"Panel: {row.filas} filas, {row.distritos} distritos y {row.accidentes} accidentes.")
    if row.filas != row.claves or row.distritos != NUM_DISTRICTS:
        raise ValueError(f"El panel debe tener una fila por distrito y hora: {row.asDict()}")
    return panel


# ==============================================================================
# PASO 2: Añadir festivos, vísperas y tendencia
# QUÉ: Unir la lista de festivos por fecha local y medir los años transcurridos.
# POR QUÉ: Los festivos cambian la movilidad; la tendencia recoge cambios lentos
# del número de accidentes entre 2019 y 2026.
# ==============================================================================
def add_calendar(frame, spark):
    days = holidays(range(FIRST_DAY.year, 2031))
    holiday = spark.createDataFrame([(d,) for d in days], "fecha date").withColumn("festivo", F.lit(1))
    eve = holiday.select(F.date_sub("fecha", 1).alias("fecha")).dropDuplicates()
    eve = eve.withColumn("vispera_festivo", F.lit(1))
    frame = frame.join(F.broadcast(holiday), "fecha", "left")
    frame = frame.join(F.broadcast(eve), "fecha", "left")
    frame = frame.fillna(0, subset=["festivo", "vispera_festivo"])
    return frame.withColumn("anios_desde_2019", F.datediff("fecha", F.lit(FIRST_DAY)) / 365.25)


# ==============================================================================
# PASO 3: Agregar el panel horario a distrito y día
# QUÉ: Sumar los accidentes de las horas de cada día local y recalcular el calendario.
# POR QUÉ: El panel tiene todas las horas de cada distrito, también las de cero
# accidentes, así que la suma da una rejilla diaria completa sin huecos.
# ==============================================================================
def daily_counts(panel):
    daily = panel.groupBy("cod_distrito", "fecha").agg(F.sum("accidentes").alias("accidentes"))
    daily = daily.withColumn("accidentes", F.col("accidentes").cast("double"))
    # Lunes = 1, como en el panel del equipo.
    daily = daily.withColumn("dia_semana", F.pmod(F.dayofweek("fecha") + 5, F.lit(7)) + 1)
    daily = daily.withColumn("mes", F.month("fecha"))
    daily = daily.withColumn("anio", F.year("fecha"))
    row = daily.agg(F.count("*").alias("filas"), F.countDistinct("fecha").alias("dias")).first()
    if row.filas != row.dias * NUM_DISTRICTS:
        raise ValueError(f"La rejilla diaria está incompleta: {row.asDict()}")
    print(f"Panel diario: {row.filas} filas distrito-día ({row.dias} días).")
    return daily


# ==============================================================================
# PASO 4: Calcular el historial diario de cada distrito
# QUÉ: Retardos de 1 y 7 días, medias de 7 y 28 días, misma semana y media ciudad.
# POR QUÉ: Todas las ventanas terminan en el día anterior (-1); si incluyeran el
# propio día, el modelo vería el recuento que debe predecir.
# ==============================================================================
def daily_history(daily):
    by_district = Window.partitionBy("cod_distrito").orderBy("fecha")
    lag = lambda n: F.lag("accidentes", n).over(by_district)
    city = daily.groupBy("fecha").agg(F.sum("accidentes").alias("ciudad"))
    city_window = Window.orderBy("fecha").rowsBetween(-7, -1)
    city = city.withColumn("ciudad_media_7", F.avg("ciudad").over(city_window) / NUM_DISTRICTS)
    daily = daily.join(city.drop("ciudad"), "fecha")
    daily = daily.withColumn("lag_1", lag(1)).withColumn("lag_7", lag(7))
    daily = daily.withColumn("media_7", F.avg("accidentes").over(by_district.rowsBetween(-7, -1)))
    daily = daily.withColumn("media_28", F.avg("accidentes").over(by_district.rowsBetween(-28, -1)))
    same_day = (lag(7) + lag(14) + lag(21) + lag(28)) / 4
    daily = daily.withColumn("media_mismo_dia_4s", same_day)
    # Los primeros 28 días no tienen historial completo.
    return daily.filter(F.col("fecha") >= F.date_add(F.lit(FIRST_DAY), WARMUP_DAYS))


# ==============================================================================
# PASO 5: Calcular el historial horario de cada distrito
# QUÉ: Retardos de 1, 24 y 168 horas, misma hora en 4 semanas y medias móviles.
# POR QUÉ: Se ordena por el instante absoluto, así un retardo de una fila es
# exactamente una hora antes, también en los cambios de hora de marzo y octubre.
# ==============================================================================
def hourly_history(panel):
    panel = panel.withColumn("accidentes", F.col("accidentes").cast("double"))
    by_district = Window.partitionBy("cod_distrito").orderBy("fecha_hora")
    by_hour = Window.partitionBy("cod_distrito", "hora").orderBy("fecha_hora")
    lag = lambda n: F.lag("accidentes", n).over(by_district)
    city = panel.groupBy("fecha_hora").agg(F.sum("accidentes").alias("ciudad"))
    city_window = Window.orderBy("fecha_hora").rowsBetween(-24, -1)
    city = city.withColumn("ciudad_24h", F.avg("ciudad").over(city_window) / NUM_DISTRICTS)
    panel = panel.join(city.drop("ciudad"), "fecha_hora")
    panel = panel.withColumn("hora_semana", (F.col("dia_semana") - 1) * 24 + F.col("hora"))
    panel = panel.withColumn("lag_1h", lag(1)).withColumn("lag_24h", lag(24)).withColumn("lag_168h", lag(168))
    panel = panel.withColumn("media_mismo_hora_4s", (lag(168) + lag(336) + lag(504) + lag(672)) / 4)
    panel = panel.withColumn("media_24h", F.avg("accidentes").over(by_district.rowsBetween(-24, -1)))
    panel = panel.withColumn("media_28d_hora", F.avg("accidentes").over(by_hour.rowsBetween(-28, -1)))
    return panel.filter(F.col("fecha") >= F.date_add(F.lit(FIRST_DAY), WARMUP_DAYS))
