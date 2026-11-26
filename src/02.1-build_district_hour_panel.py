"""Genera y valida el panel de accidentes registrados por distrito y hora."""

import argparse
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from pyspark.sql import DataFrame, SparkSession, functions as F

from accidents import consolidate_accidents
from reading import read_csv
from stations import prepare_stations
from weather import MAGNITUDES, transform_weather

ROOT = Path(__file__).resolve().parents[1]
ZONE = ZoneInfo("Europe/Madrid")
FIRST_YEAR = 2019
LAST_YEAR = 2026
START = datetime(FIRST_YEAR, 1, 1, tzinfo=ZONE)
END = datetime(LAST_YEAR, 9, 1, tzinfo=ZONE)
KEYS = ["cod_distrito", "fecha_hora"]
WEATHER = list(MAGNITUDES.values())
OUTPUT = ROOT / "data" / "processed" / "train" / "ayuntamiento" / "02-panel_distrito_hora"


# ==============================================================================
# PASO 1: Crear el calendario y cargar el catálogo
# QUÉ: Cruzar los códigos de distrito con las horas físicas del periodo.
# POR QUÉ: Los instantes UTC conservan ambas horas de otoño y omiten la
# hora inexistente de primavera. Los atributos de calendario se leen en Madrid.
# ==============================================================================
def make_grid(spark: SparkSession, districts: DataFrame) -> DataFrame:
    hours = spark.range(int(START.timestamp()), int(END.timestamp()), 3600)
    hours = hours.select(F.timestamp_seconds("id").alias("fecha_hora"))
    grid = hours.crossJoin(F.broadcast(districts))
    return with_calendar(grid)


# ==============================================================================
# PASO 1.1: Derivar los atributos de calendario del instante absoluto
# QUÉ: Compartir la misma transformación entre el panel y la inferencia.
# POR QUÉ: El modelo espera lunes = 1 y la hora local de Europe/Madrid.
# ==============================================================================
def with_calendar(grid: DataFrame) -> DataFrame:
    grid = grid.withColumn("hora_del_dia", F.hour("fecha_hora"))
    grid = grid.withColumn("dia_semana", F.pmod(F.dayofweek("fecha_hora") + 5, F.lit(7)) + 1)
    grid = grid.withColumn("mes", F.month("fecha_hora"))
    return grid.withColumn("anio", F.year("fecha_hora"))


# ==============================================================================
# PASO 2: Consolidar y clasificar los accidentes
# QUÉ: Obtener la hora del batch y separar expedientes que no se pueden ubicar.
# POR QUÉ: La primera ocurrencia resuelve horas ambiguas sin duplicar casos.
# Si Spark adelanta una hora inexistente, se detecta antes de asignar la casilla.
# ==============================================================================
def accident_counts(spark: SparkSession, districts: DataFrame) -> tuple[DataFrame, int]:
    pattern = ROOT / "data" / "accidentes" / "accidentes-*.csv"
    raw = read_csv(spark, str(pattern))
    accidents, missing_case = consolidate_accidents(raw)
    if missing_case.limit(1).count():
        raise ValueError("Hay filas sin expediente en la fuente de accidentes.")

    cases = accidents.select("fecha_accidente", "hora_del_dia",
                             F.col("hora_referencia").alias("fecha_hora"),
                             F.col("cod_distrito").cast("int").alias("cod_distrito"))
    cases = cases.join(F.broadcast(districts), "cod_distrito", "left")
    invalid_hour = (F.col("fecha_hora").isNull() | F.col("fecha_accidente").isNull()
                    | (F.hour("fecha_hora") != F.col("hora_del_dia"))
                    | (F.to_date("fecha_hora") != F.col("fecha_accidente")))
    outside = (F.col("fecha_hora") < F.lit(START)) | (F.col("fecha_hora") >= F.lit(END))
    reason = (F.when(invalid_hour, "hora inválida o inexistente")
              .when(outside, "fuera del periodo")
              .when(F.col("distrito").isNull(), "distrito no asignable")
              .otherwise("incluido"))
    cases = cases.withColumn("estado", reason)
    counts = cases.groupBy("estado", *KEYS).agg(F.count("*").alias("num_accidentes")).persist()
    summary = counts.groupBy("estado").sum("num_accidentes").collect()
    totals = {row[0]: row[1] for row in summary}
    print(f"Expedientes consolidados por estado: {totals}", flush=True)
    return counts.filter(F.col("estado") == "incluido").drop("estado"), totals.get("incluido", 0)


# ==============================================================================
# PASO 3: Preparar la meteorología independiente
# QUÉ: Cargar estaciones y reutilizar la agregación horaria del batch.
# POR QUÉ: Las mediciones deben poder unirse también a horas sin accidente.
# ==============================================================================
def district_weather(spark: SparkSession, config: Path) -> DataFrame:
    station_file = ROOT / "data" / "estaciones" / "estaciones-metereologicas.csv"
    stations = prepare_stations(spark, str(station_file), config)
    raw = read_csv(spark, str(ROOT / "data" / "meteorologia" / "*.csv"))
    _, _, weather = transform_weather(raw, stations)
    weather = weather.select(F.col("distrito_estacion").alias("cod_distrito"),
                             F.col("instante").alias("fecha_hora"), *WEATHER)
    print("Esquema de la meteorología por distrito-hora:", flush=True)
    weather.printSchema()
    return weather


# ==============================================================================
# PASO 4: Incorporar recuentos, etiqueta y meteorología
# QUÉ: Unir ambas fuentes a la cuadrícula completa por código e instante.
# POR QUÉ: Solo la ausencia de un recuento se convierte en cero.
# ==============================================================================
def build_panel(spark: SparkSession, districts: DataFrame, config: Path) -> tuple[DataFrame, int]:
    grid = make_grid(spark, districts)
    print("Ejemplo de calendario en Europe/Madrid:", flush=True)
    grid.orderBy(*reversed(KEYS)).show(3)
    counts, expected_accidents = accident_counts(spark, districts)
    panel = grid.join(counts, KEYS, "left")
    panel = panel.fillna(0, subset=["num_accidentes"])
    panel = panel.withColumn("label", (F.col("num_accidentes") > 0).cast("int"))
    panel = panel.join(district_weather(spark, config), KEYS, "left")
    return panel, expected_accidents


# ==============================================================================
# PASO 5: Calcular métricas en una agregación anual
# QUÉ: Resumir el dominio de etiquetas, las claves y la cobertura meteorológica.
# POR QUÉ: La agregación combina comprobaciones y devuelve solo ocho filas.
# ==============================================================================
def annual_metrics(panel: DataFrame) -> list:
    has_weather = F.coalesce(*WEATHER).isNotNull()
    label = F.col("label")
    accidents = F.col("num_accidentes")
    invalid = (label.isNull() | ~label.isin(0, 1) | accidents.isNull() | (accidents < 0)
               | (label != (accidents > 0).cast("int")))
    metrics = [
        F.count("*").alias("rows"),
        F.countDistinct(F.struct(*KEYS)).alias("keys"),
        F.countDistinct("cod_distrito").alias("districts"),
        F.min(F.unix_seconds("fecha_hora")).alias("first"),
        F.max(F.unix_seconds("fecha_hora")).alias("last"),
        F.count_if(label == 1).alias("positive"),
        F.count_if(label == 0).alias("negative"),
        F.count_if(invalid).alias("invalid"),
        F.sum(accidents).alias("accidents"),
        F.count_if(has_weather).alias("weather"),
        F.count_if((label == 0) & has_weather).alias("zero_with_weather"),
    ]
    metrics.extend(F.count_if(F.col(name).isNull()).alias(name) for name in WEATHER)
    return panel.groupBy("anio").agg(*metrics).orderBy("anio").collect()


# ==============================================================================
# PASO 6: Contrastar las métricas con el calendario y los expedientes
# QUÉ: Comprobar límites, distritos, cardinalidad, etiquetas y suma de recuentos.
# POR QUÉ: Una unión que multiplique filas o pierda accidentes debe fallar.
# ==============================================================================
def validate_metrics(metrics: list, district_total: int, expected_accidents: int | None) -> None:
    if [row.anio for row in metrics] != list(range(FIRST_YEAR, LAST_YEAR + 1)):
        raise ValueError("Los años del Parquet no coinciden con el periodo.")
    for row in metrics:
        first = int(datetime(row.anio, 1, 1, tzinfo=ZONE).timestamp())
        end = min(END, datetime(row.anio + 1, 1, 1, tzinfo=ZONE))
        last = int(end.timestamp()) - 3600
        expected_rows = ((last - first) // 3600 + 1) * district_total
        if not (row.rows == row.keys == expected_rows and row.districts == district_total
                and row.first == first and row.last == last):
            raise ValueError(f"Calendario o cardinalidad incorrectos en {row.anio}: {row}")
        if row.invalid or row.positive + row.negative != row.rows:
            raise ValueError(f"Etiquetas o recuentos inválidos en {row.anio}: {row}")
    total_accidents = sum(row.accidents for row in metrics)
    if expected_accidents is not None and total_accidents != expected_accidents:
        raise ValueError("La suma de accidentes no coincide con los expedientes incluidos.")
    if not any(row.zero_with_weather for row in metrics):
        raise ValueError("El panel no contiene horas sin accidentes con meteorología.")


# ==============================================================================
# PASO 7: Mostrar un resumen reproducible
# QUÉ: Imprimir dimensiones, clases, cobertura y nulos por magnitud.
# POR QUÉ: El registro de ejecución permite comprobar el producto sin volcarlo.
# ==============================================================================
def print_metrics(metrics: list) -> None:
    rows = sum(row.rows for row in metrics)
    positive = sum(row.positive for row in metrics)
    negative = sum(row.negative for row in metrics)
    weather = sum(row.weather for row in metrics)
    accidents = sum(row.accidents for row in metrics)
    zero_with_weather = sum(row.zero_with_weather for row in metrics)
    first = datetime.fromtimestamp(metrics[0].first, ZONE)
    last = datetime.fromtimestamp(metrics[-1].last, ZONE)
    print(f"Filas: {rows:,} · distritos: {metrics[0].districts} · claves únicas: {rows:,}")
    print(f"Periodo (Madrid): {first.isoformat()} a {last.isoformat()}")
    print(f"Label 1: {positive:,} · label 0: {negative:,} · accidentes: {accidents:,}")
    print(f"Alguna medición: {weather:,} ({weather / rows:.2%})")
    print(f"Horas-distrito sin accidente con medición: {zero_with_weather:,}")
    for row in metrics:
        print(f"{row.anio}: {row.rows:,} filas")
    for name in WEATHER:
        missing = sum(row[name] for row in metrics)
        print(f"{name}: {missing:,} nulos ({missing / rows:.2%})", flush=True)


# ==============================================================================
# PASO 8: Comprobar y publicar el Parquet
# QUÉ: Leer el archivo con Spark, comprobar tipos y validar el contenido.
# POR QUÉ: Solo se publica una salida completa y legible que supera los controles.
# ==============================================================================
def validate_parquet(panel: DataFrame, districts: DataFrame, expected_accidents: int | None) -> None:
    types = dict.fromkeys(["cod_distrito", "hora_del_dia", "dia_semana", "mes", "anio", "label"], "int")
    types.update({"fecha_hora": "timestamp", "distrito": "string", "num_accidentes": "bigint"})
    types.update(dict.fromkeys(WEATHER, "double"))
    if dict(panel.dtypes) != types:
        raise ValueError(f"Esquema Parquet inesperado: {panel.dtypes}")
    print("Esquema leído desde Parquet:", flush=True)
    panel.printSchema()
    # El catálogo es pequeño. La muestra de claves no asignables debe quedar vacía.
    catalog = F.broadcast(districts)
    bad_keys = panel.join(catalog, ["cod_distrito", "distrito"], "left_anti")
    if bad_keys.limit(1).count():
        raise ValueError("El Parquet contiene un distrito o nombre fuera del catálogo.")
    metrics = annual_metrics(panel)
    validate_metrics(metrics, districts.count(), expected_accidents)
    print_metrics(metrics)


# ==============================================================================
# PASO 9: Ejecutar la generación o volver a validar
# QUÉ: Configurar la sesión, cargar distritos y ejecutar el modo solicitado.
# POR QUÉ: La zona y las entradas coinciden con el batch y el CSV se preserva.
# ==============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Ruta del directorio Parquet")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-only", action="store_true", help="Valida un Parquet existente")
    mode.add_argument("--export-csv", action="store_true", help="Exporta un Parquet existente a CSV")
    args = parser.parse_args()
    if not (args.validate_only or args.export_csv) and args.output.exists():
        parser.error(f"La salida ya existe: {args.output}. Indica otra ruta.")
    csv_path = args.output.with_name(args.output.name + ".csv")
    if not args.validate_only and csv_path.exists():
        parser.error(f"El CSV ya existe: {csv_path}. Indica otra ruta.")
    spark = (SparkSession.builder.appName("PanelDistritoHora").master("local[2]")
             .config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.session.timeZone", ZONE.key)
             .config("spark.sql.legacy.timeParserPolicy", "CORRECTED").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        if args.export_csv:
            write_csv(spark.read.parquet(str(args.output)), csv_path)
            return
        run_panel(spark, args, csv_path)
    finally:
        spark.stop()


# ==============================================================================
# PASO 9.1: Seleccionar la operación del panel
# QUÉ: Validar una salida existente o generar las dos representaciones.
# POR QUÉ: El CSV refleja exactamente el Parquet que se acaba de comprobar.
# ==============================================================================
def run_panel(spark: SparkSession, args: argparse.Namespace, csv_path: Path) -> None:
    config_path = ROOT / "config" / "districts.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    rows = [(int(code), name) for code, name in config["distritos"].items()]
    if len(rows) != 21 or len({code for code, _ in rows}) != 21:
        raise ValueError("Se esperaban 21 códigos de distrito distintos.")
    districts = spark.createDataFrame(rows, "cod_distrito int, distrito string")
    if args.validate_only:
        validate_parquet(spark.read.parquet(str(args.output)), districts, None)
    else:
        write_panel(spark, districts, config_path, args.output)
        write_csv(spark.read.parquet(str(args.output)), csv_path)


# ==============================================================================
# PASO 10: Guardar sin sobrescribir
# QUÉ: Escribir en un directorio temporal junto al destino y validar su lectura.
# POR QUÉ: Una validación fallida no debe dejar un panel publicado.
# ==============================================================================
def write_panel(spark: SparkSession, districts: DataFrame, config: Path, output: Path) -> None:
    panel, expected_accidents = build_panel(spark, districts, config)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".panel-", dir=output.parent) as directory:
        staging = Path(directory) / "parquet"
        panel.write.parquet(str(staging))
        validate_parquet(spark.read.parquet(str(staging)), districts, expected_accidents)
        if output.exists():
            raise FileExistsError(f"La salida ya existe: {output}")
        staging.rename(output)
    print(f"Panel guardado en {output}", flush=True)


# ==============================================================================
# PASO 11: Exportar un CSV para inspección
# QUÉ: Escribir un solo archivo con cabecera y horas locales con su offset.
# POR QUÉ: Se puede abrir directamente y distinguir ambas horas de otoño.
# ==============================================================================
def write_csv(panel: DataFrame, output: Path) -> None:
    with TemporaryDirectory(prefix=".panel-csv-", dir=output.parent) as directory:
        staging = Path(directory) / "csv"
        ordered = panel.coalesce(1).sortWithinPartitions("fecha_hora", "cod_distrito")
        writer = ordered.write.option("header", True).option("sep", ";")
        writer = writer.option("timestampFormat", "yyyy-MM-dd'T'HH:mm:ssXXX")
        writer.csv(str(staging))
        part = next(staging.glob("part-*.csv"))
        output.hardlink_to(part)
    print(f"CSV guardado en {output}", flush=True)


if __name__ == "__main__":
    main()
