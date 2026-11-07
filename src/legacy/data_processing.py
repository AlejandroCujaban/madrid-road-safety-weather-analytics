from pathlib import Path
import shutil
from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def estandarizar_distritos(df):
    distritos_oficiales = {
        1: "Centro", 2: "Arganzuela", 3: "Retiro", 4: "Salamanca",
        5: "Chamartín", 6: "Tetuán", 7: "Chamberí", 8: "Fuencarral-El Pardo",
        9: "Moncloa-Aravaca", 10: "Latina", 11: "Carabanchel", 12: "Usera",
        13: "Puente de Vallecas", 14: "Moratalaz", 15: "Ciudad Lineal",
        16: "Hortaleza", 17: "Villaverde", 18: "Villa de Vallecas",
        19: "Vicálvaro", 20: "San Blas-Canillejas", 21: "Barajas"
    }

    map_cod_a_nombre = F.create_map([F.lit(x) for pair in distritos_oficiales.items() for x in (pair[0], pair[1])])

    df_clean = df.withColumn("cod_distrito_num", F.col("cod_distrito").cast("integer"))
    df_clean = df_clean.withColumn("distrito_estandar", map_cod_a_nombre[F.col("cod_distrito_num")])

    return (
        df_clean
        .withColumn("cod_distrito", F.col("cod_distrito_num"))
        .withColumn("distrito", F.coalesce(F.col("distrito_estandar"), F.col("distrito")))
        .drop("cod_distrito_num", "distrito_estandar")
    )


def unificar_y_expandir_por_vehiculo_spark(
        data_dir: Path | str = None,
        patron: str = "accidentes-*.csv",
        guardar_resultado: bool = True
):
    if data_dir is None:
        data_dir = Path(__file__).resolve().parent.parent / "data"
    else:
        data_dir = Path(data_dir)

    print("-" * 70)
    print("INICIANDO PIPELINE CON COLUMNAS SELECCIONADAS Y EXPANSION POR VEHICULO")
    print("-" * 70)

    spark = (
        SparkSession.builder
        .appName("UnificacionAccidentesVehiculos")
        .master("local[*]")
        .config("spark.sql.legacy.timeParserPolicy", "LEGACY")
        .getOrCreate()
    )

    patron_busqueda = str(data_dir / patron)
    print(f"\n1. Carga de archivos CSV")
    print(f"Ruta de busqueda: {patron_busqueda}")

    df = (
        spark.read
        .option("header", "true")
        .option("sep", ";")
        .option("encoding", "UTF-8")
        .option("multiLine", "true")
        .csv(patron_busqueda)
    )

    for col_name in df.columns:
        clean_col = col_name.strip().replace('﻿', '')
        if clean_col != col_name:
            df = df.withColumnRenamed(col_name, clean_col)

    registros_implicados_iniciales = df.count()
    print(f"Registros iniciales (personas): {registros_implicados_iniciales}")

    # 2. Estandarización de Distritos
    print("\n2. Estandarizando distritos...")
    df = estandarizar_distritos(df)

    # 3. Consolidación inicial a nivel de Accidente (num_expediente)
    print("\n3. Consolidando accidentes y calculando total de vehiculos...")
    df_accidente = df.groupBy("num_expediente").agg(
        F.first("fecha", ignorenulls=True).alias("fecha"),
        F.first("hora", ignorenulls=True).alias("hora"),
        F.first("cod_distrito", ignorenulls=True).alias("cod_distrito"),
        F.first("distrito", ignorenulls=True).alias("distrito"),
        F.first("tipo_accidente", ignorenulls=True).alias("tipo_accidente"),
        F.first("estado_meteorológico", ignorenulls=True).alias("estado_meteorológico"),
        F.first("positiva_alcohol", ignorenulls=True).alias("positiva_alcohol"),
        F.first("positiva_droga", ignorenulls=True).alias("positiva_droga"),
        # Total de vehículos distintos por expediente (mínimo 1)
        F.greatest(F.lit(1), F.countDistinct("tipo_vehiculo")).alias("total_vehiculos")
    )

    total_accidentes_unicos = df_accidente.count()
    print(f"Accidentes unicos consolidados: {total_accidentes_unicos}")

    # 4. Multiplicación de registros según total_vehiculos
    print("\n4. Duplicando filas por cantidad de vehiculos involucrados...")

    # Creamos un array con 'total_vehiculos' elementos y explotamos las filas
    df_expandido = df_accidente.withColumn(
        "id_vehiculo_instancia",
        F.explode(F.sequence(F.lit(1), F.col("total_vehiculos")))
    ).drop("id_vehiculo_instancia")

    # Selección final de columnas solicitadas
    columnas_finales = [
        "fecha",
        "hora",
        "cod_distrito",
        "distrito",
        "tipo_accidente",
        "estado_meteorológico",
        "positiva_alcohol",
        "positiva_droga",
        "total_vehiculos"
    ]
    df_final = df_expandido.select(columnas_finales)

    registros_expandidos_finales = df_final.count()

    print("\n5. RESUMEN DE TRANSFORMACIONES")
    print("-" * 50)
    print(f"Accidentes unicos:               {total_accidentes_unicos}")
    print(f"Total registros finales creados: {registros_expandidos_finales} (1 fila por vehiculo)")
    print("-" * 50)

    # 5. Exportación
    if guardar_resultado:
        output_dir = data_dir / "processed"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "accidentes_unificados.csv"
        temp_dir = output_dir / "temp_spark_out"

        (
            df_final.coalesce(1)
            .write
            .mode("overwrite")
            .option("header", "true")
            .option("sep", ";")
            .option("encoding", "UTF-8")
            .csv(str(temp_dir))
        )

        temp_file = list(temp_dir.glob("part-*.csv"))[0]
        shutil.move(str(temp_file), str(output_path))
        shutil.rmtree(temp_dir)

        print("\n6. EXPORTACION COMPLETADA")
        print(f"Archivo final guardado en: {output_path}")
        print("-" * 70)

    spark.stop()


if __name__ == "__main__":
    unificar_y_expandir_por_vehiculo_spark()