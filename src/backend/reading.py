"""Shared reader for the original municipal CSV files."""
from pyspark.sql import SparkSession, DataFrame


def read_csv(spark: SparkSession, path: str) -> DataFrame:
    return (spark.read.option("header", True).option("sep", ";")
            .option("encoding", "UTF-8").csv(path))
