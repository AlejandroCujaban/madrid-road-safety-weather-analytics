import json
from pathlib import Path
from pyspark.sql import SparkSession, functions as F
from accidents import consolidate_accidents
from weather import transform_weather, MAGNITUDES
from dataset import join_weather
from stations import prepare_stations
from reading import read_csv

spark = (SparkSession.builder.master('local[2]').appName('AuditMadridKeys')
         .config('spark.sql.shuffle.partitions', '8')
         .config('spark.sql.session.timeZone', 'Europe/Madrid')
         .config('spark.sql.legacy.timeParserPolicy', 'CORRECTED').getOrCreate())
spark.sparkContext.setLogLevel('ERROR')
try:
    accidents, _ = consolidate_accidents(read_csv(spark, 'data/accidentes/*.csv'))
    stations = prepare_stations(spark, 'data/estaciones/estaciones-metereologicas.csv',
                                Path('config/districts.json'))
    weather, station_hour, district = transform_weather(read_csv(spark, 'data/meteorologia/*.csv'), stations)
    district = district.persist()
    has_weather = F.coalesce(*MAGNITUDES.values()).isNotNull()
    result = join_weather(accidents, district).agg(
        F.count('*').alias('joined_rows'),
        F.countDistinct('num_expediente').alias('unique_cases_after_join'),
        F.count_if('meteorologia_disponible').alias('matched_key'),
        F.count_if(has_weather).alias('any_exported_measurement'),
        F.count_if(F.col('hora_referencia').isNull()).alias('null_hour')
    ).first().asDict()
    period = district.filter("instante >= '2019-01-01' AND instante < '2026-09-01'")
    result["grid"] = period.agg(
        F.count("*").alias("keys"),
        F.count_if(has_weather).alias("any"),
        F.count_if(F.greatest(*[F.col(c).isNull().cast("int")
                               for c in MAGNITUDES.values()]) == 0).alias("all"),
    ).first().asDict()
    sample = spark.sql("""
        SELECT CAST(day AS STRING) AS day, hour,
               CAST(CAST(day AS TIMESTAMP) + INTERVAL 1 HOUR * hour AS STRING) AS local_label,
               unix_timestamp(CAST(day AS TIMESTAMP) + INTERVAL 1 HOUR * hour) AS epoch
        FROM VALUES (DATE '2024-03-31', 2), (DATE '2024-03-31', 24),
                    (DATE '2024-10-27', 2), (DATE '2024-10-27', 3),
                    (DATE '2024-10-27', 24) AS sample(day, hour)
    """)
    result["clock_sample"] = [row.asDict() for row in sample.collect()]
    print(json.dumps(result, indent=2), flush=True)
finally:
    spark.stop()
