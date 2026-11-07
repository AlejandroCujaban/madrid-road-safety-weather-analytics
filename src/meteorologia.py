"""Transformación de las mediciones por estación y agregación por distrito y hora."""
from pyspark.sql import DataFrame, functions as F

MAGNITUDES = {
    81: "velocidad_viento", 82: "direccion_viento", 83: "temperatura",
    86: "humedad_relativa", 87: "presion_barometrica", 88: "radiacion_solar",
    89: "precipitacion",
}
def transformar_meteorologia(raw: DataFrame, stations: DataFrame) -> tuple[DataFrame, DataFrame, DataFrame]:
    """De columnas H01-H24 a observaciones; H24 es medianoche del día siguiente."""
    raw = raw.select(*[F.col(c).alias(c.lstrip("\ufeff")) for c in raw.columns])
    raw = raw.withColumn("archivo_meteorologia", F.input_file_name())
    hourly = F.array(*[F.struct(F.lit(h).alias("hora"), F.col(f"H{h:02d}").alias("valor"),
                               F.col(f"V{h:02d}").alias("validacion")) for h in range(1, 25)])
    observations = (raw.select("ESTACION", "MAGNITUD", "ANO", "MES", "DIA", "PUNTO_MUESTREO", "archivo_meteorologia", F.explode(hourly).alias("h"))
                    .select(F.col("ESTACION").cast("int").alias("estacion"),
                            F.col("MAGNITUD").cast("int").alias("magnitud"),
                            F.col("PUNTO_MUESTREO").alias("punto_muestreo"), "archivo_meteorologia",
                            F.to_date(F.concat_ws("-", "ANO", F.lpad("MES", 2, "0"), F.lpad("DIA", 2, "0")), "yyyy-MM-dd").alias("fecha"),
                            F.col("h.hora").alias("hora"), F.col("h.valor").cast("double").alias("valor"),
                            F.upper(F.trim(F.col("h.validacion"))).alias("validacion")))
    observations = (observations.withColumn("instante", F.to_timestamp(F.col("fecha")) + F.expr("INTERVAL 1 HOUR") * F.col("hora"))
                    .join(F.broadcast(stations), "estacion", "left"))
    valid = observations.filter((F.col("validacion") == "V") & F.col("valor").isNotNull() & F.col("instante").isNotNull())
    # Duplicados idénticos no pesan más; valores incompatibles se excluyen.
    station_hour = (valid.groupBy("estacion", "distrito_estacion", "instante", "magnitud")
                    .agg(F.countDistinct("valor").alias("valores_distintos"), F.min("valor").alias("valor"))
                    .withColumn("conflicto", F.col("valores_distintos") > 1))
    usable = station_hour.filter(~F.col("conflicto") & F.col("distrito_estacion").isNotNull())
    # Dirección es circular: promedio vectorial, no media aritmética.
    district = (usable.groupBy("distrito_estacion", "instante", "magnitud")
                .agg(F.avg("valor").alias("media"), F.avg(F.sin(F.radians("valor"))).alias("seno"),
                     F.avg(F.cos(F.radians("valor"))).alias("coseno"), F.count("*").alias("estaciones"))
                .withColumn("media", F.when(F.col("magnitud") == 82,
                    F.when((F.abs(F.col("seno")) + F.abs(F.col("coseno"))) > 1e-12,
                           F.pmod(F.degrees(F.atan2("seno", "coseno")), F.lit(360.0))))
                    .otherwise(F.col("media"))))
    cols = []
    for code, name in MAGNITUDES.items():
        cols.extend([F.max(F.when(F.col("magnitud") == code, F.col("media"))).alias(name),
                     F.max(F.when(F.col("magnitud") == code, F.col("estaciones"))).alias(f"n_estaciones_{name}")])
    wide = district.groupBy("distrito_estacion", "instante").agg(*cols)
    return observations, station_hour, wide


