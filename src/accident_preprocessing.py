"""Preprocesa los accidentes: implicados limpios y una fila por accidente (Parquet)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F

from accident_cleaning import clean_people, malformed_numbers, summarize_accidents, unmapped_values
from reading import read_csv

ROOT = Path(__file__).resolve().parents[1]


def null_rates(df: DataFrame, columns: list[str]) -> dict:
    row = df.agg(*[F.avg(F.col(f"`{c}`").isNull().cast("int")).alias(c) for c in columns]).first()
    return {c: round(row[c], 4) for c in columns}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "accidentes")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data" / "processed")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "preprocesado" / "resumen_accidentes.json")
    args = parser.parse_args()
    people_path = args.output_dir / "accidentes_implicados.parquet"
    accidents_path = args.output_dir / "accidentes.parquet"
    for path in (people_path, accidents_path, args.report):
        if path.exists():
            raise SystemExit(f"La salida ya existe: {path}. Elige otra ruta para no sobrescribirla.")

    spark = (SparkSession.builder.appName("PreprocesadoAccidentesMadrid").master("local[2]")
             .config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.legacy.timeParserPolicy", "CORRECTED").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        print("1. Leyendo y limpiando implicados...", flush=True)
        raw = read_csv(spark, str(args.data_dir / "accidentes-*.csv"))
        raw_rows = raw.count()
        malformed = malformed_numbers(raw)
        print(f"   Valores numéricos mal formados (pasan a nulo): {malformed}", flush=True)
        people = clean_people(raw).cache()
        people_rows = people.count()
        if people_rows != raw_rows:
            raise ValueError(f"Se han perdido filas: {raw_rows} leídas, {people_rows} limpias.")
        if people.filter(F.col("num_expediente").isNull()).limit(1).count():
            raise ValueError("Hay filas sin expediente; revisa los datos antes de continuar.")
        unmapped = unmapped_values(people)
        if unmapped:
            raise ValueError(f"Valores sin grupo asignado (añádelos a accident_cleaning.py): {unmapped}")
        bad_dates = people.filter(F.col("fecha_accidente").isNull() | F.col("fecha_hora").isNull()).count()
        print(f"   Filas: {people_rows:,}; fechas u horas no válidas: {bad_dates}", flush=True)

        print("2. Resumiendo una fila por accidente...", flush=True)
        accidents = summarize_accidents(people).cache()
        n_accidents = accidents.count()
        n_ids = people.select("num_expediente").distinct().count()
        conflict_cols = [c for c in accidents.columns if c.startswith("conflicto_")]
        conflicts = accidents.agg(*[F.sum(F.col(f"`{c}`").cast("int")).alias(c) for c in conflict_cols]).first().asDict()
        print(f"   Accidentes: {n_accidents:,} (expedientes distintos: {n_ids:,})", flush=True)
        print(f"   Campos en conflicto: {sum(conflicts.values())}", flush=True)
        if n_accidents != n_ids:
            raise ValueError("El número de accidentes no coincide con los expedientes distintos.")

        print("3. Escribiendo Parquet...", flush=True)
        people.write.parquet(str(people_path), mode="errorifexists")
        accidents.write.parquet(str(accidents_path), mode="errorifexists")

        severity = {r["gravedad_max"] or "desconocida": r["count"]
                    for r in accidents.groupBy("gravedad_max").count().collect()}
        target = {str(r["grave_o_fallecido"]): r["count"]
                  for r in accidents.groupBy("grave_o_fallecido").count().collect()}
        report = {
            "entrada": str(args.data_dir / "accidentes-*.csv"),
            "filas_leidas": raw_rows,
            "implicados": people_rows,
            "accidentes": n_accidents,
            "fechas_u_horas_no_validas": bad_dates,
            "numeros_mal_formados_a_nulo": malformed,
            "conflictos_por_campo": conflicts,
            "gravedad_max_accidentes": severity,
            "grave_o_fallecido": target,
            "nulos_implicados": null_rates(people, people.columns),
            "nulos_accidentes": null_rates(accidents, accidents.columns),
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"4. Terminado. Salidas: {people_path}, {accidents_path}; resumen: {args.report}", flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
