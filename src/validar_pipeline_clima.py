"""Resume la cobertura meteorológica del CSV final."""
import argparse
from pathlib import Path

from pyspark.sql import SparkSession, functions as F


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archivo", type=Path)
    args = parser.parse_args()
    spark = SparkSession.builder.master("local[2]").appName("ValidarAccidentesClima").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    try:
        df = spark.read.option("header", True).option("sep", ";").csv(str(args.archivo))
        clima = ["velocidad_viento", "direccion_viento", "temperatura", "humedad_relativa", "presion_barometrica", "radiacion_solar", "precipitacion"]
        result = df.agg(F.count("*").alias("filas"),
                        F.sum(F.when(F.coalesce(*[F.col(c) for c in clima]).isNotNull(), 1).otherwise(0)).alias("con_meteorologia")).first()
        print(f"Filas: {result.filas}; con alguna medición meteorológica: {result.con_meteorologia}")
        print("El CSV no contiene expediente; la unicidad debe verificarse antes de exportar.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
