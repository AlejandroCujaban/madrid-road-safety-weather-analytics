"""Join accidents to weather available for their district and hour."""
from pyspark.sql import DataFrame, functions as F


def join_weather(accidents: DataFrame, weather: DataFrame) -> DataFrame:
    result = accidents.join(weather, (accidents.cod_distrito.cast("int") == weather.distrito_estacion) &
                            (accidents.hora_referencia == weather.instante), "left")
    return result.withColumn("meteorologia_disponible", F.col("instante").isNotNull()).drop("distrito_estacion", "instante")


def prepare_output(df: DataFrame) -> DataFrame:
    """Select date, time, district, recorded conditions and weather variables."""
    mediciones = [
        "velocidad_viento", "direccion_viento", "temperatura", "humedad_relativa",
        "presion_barometrica", "radiacion_solar", "precipitacion",
    ]
    columnas = ["fecha_accidente", "hora", "cod_distrito", "distrito", "estado_meteorológico"] + mediciones
    ordenado = df.orderBy(F.col("fecha_accidente").asc_nulls_last(),
                          F.col("hora_del_dia").asc_nulls_last(),
                          F.col("minuto_del_dia").asc_nulls_last(),
                          F.col("segundo_del_dia").asc_nulls_last(),
                          F.col("num_expediente").asc())
    return ordenado.select(*columnas)


