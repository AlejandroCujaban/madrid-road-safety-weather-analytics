"""Asocia estaciones con distritos usando la configuración del proyecto.

La asignación procede del cruce previo de coordenadas con los límites oficiales.
Una estación nueva necesita revisión cartográfica antes de añadirse al JSON.
"""
import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F
from lectura import leer_csv


def preparar_estaciones(spark: SparkSession, path: str, config_path: Path) -> DataFrame:
    with config_path.open(encoding="utf-8") as config_file:
        config = json.load(config_file)
    distritos = config["distritos"]
    asignaciones = config["estaciones"]
    if any(str(distrito) not in distritos for distrito in asignaciones.values()):
        raise ValueError("La configuración contiene distritos de estación desconocidos")
    filas = [(int(estacion), int(distrito)) for estacion, distrito in asignaciones.items()]
    mapa = spark.createDataFrame(filas, "estacion int, distrito_estacion int")
    estaciones = leer_csv(spark, path).select(
        F.col("CÓDIGO_CORTO").cast("int").alias("estacion"),
        F.col("ESTACION").alias("nombre_estacion"),
    )
    if estaciones.groupBy("estacion").count().filter("estacion IS NULL OR count > 1").limit(1).count():
        raise ValueError("Los códigos de estación deben ser únicos y no nulos")
    sin_asignar = estaciones.join(mapa, "estacion", "left_anti")
    if sin_asignar.limit(1).count():
        print("   Estaciones sin distrito configurado:", flush=True)
        sin_asignar.show(truncate=False)
    return estaciones.join(F.broadcast(mapa), "estacion", "left")
