"""Lectura común de los CSV originales del Ayuntamiento."""
from pyspark.sql import SparkSession, DataFrame


def leer_csv(spark: SparkSession, path: str) -> DataFrame:
    return (spark.read.option("header", True).option("sep", ";")
            .option("encoding", "UTF-8").csv(path))
