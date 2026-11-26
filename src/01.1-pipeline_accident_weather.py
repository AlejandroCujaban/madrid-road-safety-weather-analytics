"""Construye tablas reproducibles de accidentes y meteorología con PySpark."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from pyspark.sql import SparkSession, functions as F
from accidents import consolidate_accidents
from weather import transform_weather
from stations import prepare_stations
from dataset import prepare_output, join_weather
from reading import read_csv


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "districts.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "processed" / "train" / "ayuntamiento" / "01-accidentes_meteorologia_ayuntamiento.csv")
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"La salida ya existe: {args.output}. Elige otra ruta para no sobrescribirla.")
    spark = (SparkSession.builder.appName("AccidentesMeteorologiaMadrid").master("local[2]")
             .config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.session.timeZone", "Europe/Madrid")
             .config("spark.sql.legacy.timeParserPolicy", "CORRECTED").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        print("1. Leyendo y consolidando accidentes por expediente...", flush=True)
        accidents, invalid = consolidate_accidents(read_csv(spark, str(args.data_dir / "accidentes" / "accidentes-*.csv")))
        invalid_count = invalid.count()
        print(f"   Filas sin expediente: {invalid_count}", flush=True)
        if invalid_count:
            raise ValueError("Hay filas sin expediente; revisa los datos antes de continuar.")
        conflict_columns = [c for c in accidents.columns if c.startswith("conflicto_")]
        conflictos = accidents.agg(*[F.sum(F.col(c).cast("int")).alias(c) for c in conflict_columns]).first()
        print("   Conflictos por campo: " + ", ".join(f"{c}={conflictos[c] or 0}" for c in conflict_columns), flush=True)
        print("2. Preparando estaciones y observaciones meteorológicas horarias...", flush=True)
        stations = prepare_stations(spark, str(args.data_dir / "estaciones" /"estaciones-metereologicas.csv"), args.config)
        _, station_hour, district = transform_weather(read_csv(spark, str(args.data_dir / "meteorologia" / "*.csv")), stations)
        print("3. Comprobando conflictos meteorológicos...", flush=True)
        print(f"   Estación/hora/magnitud con valores contradictorios: {station_hour.filter('conflicto').count()}", flush=True)
        print("4. Uniendo por distrito y hora; los accidentes sin mediciones se conservan...", flush=True)
        final = prepare_output(join_weather(accidents, district))
        print("5. Escribiendo el CSV final. Esta operación puede tardar varios minutos...", flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        total = con_clima = 0
        output = args.output.open("x", encoding="utf-8", newline="")
        try:
            with output:
                writer = csv.writer(output, delimiter=";", lineterminator="\n")
                writer.writerow(final.columns)
                for row in final.toLocalIterator():
                    writer.writerow(row)
                    total += 1
                    con_clima += int(any(row[c] is not None for c in ("velocidad_viento", "direccion_viento", "temperatura", "humedad_relativa", "presion_barometrica", "radiacion_solar", "precipitacion")))
                    if total % 25000 == 0:
                        print(f"   Filas exportadas: {total:,}", flush=True)
        except Exception:
            args.output.unlink(missing_ok=True)
            raise
        print(f"6. Terminado: {total:,} accidentes; {con_clima:,} con alguna medición meteorológica.", flush=True)
        print(f"   Archivo: {args.output}", flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
