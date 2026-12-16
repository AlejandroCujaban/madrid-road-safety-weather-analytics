"""Construye la base analítica local desde las tres fuentes municipales."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data/processed"
TRAIN = PROCESSED / "train/ayuntamiento"
DATABASE = PROCESSED / "madrid.duckdb"
QUALITY = PROCESSED / "dashboard/calidad_estaciones.csv"
WEATHER = ("velocidad_viento direccion_viento temperatura humedad_relativa "
           "presion_barometrica radiacion_solar precipitacion").split()


# ==============================================================================
# PASO 1: Declarar las fuentes y tipos
# QUÉ: Leer ambos CSV con tipos explícitos y el Parquet con su esquema físico.
# POR QUÉ: Una muestra vacía puede ocultar un tipo y Spark escribe horas UTC.
# ==============================================================================
def sources(db):
    types = dict.fromkeys(WEATHER, "DOUBLE")
    types.update(fecha_accidente="DATE", hora="TIME", cod_distrito="INTEGER",
                 distrito="VARCHAR", estado_meteorológico="VARCHAR")
    accidents = TRAIN / "01-accidentes_meteorologia_ayuntamiento.csv"
    db.read_csv(str(accidents), delimiter=";", header=True, dtype=types,
                date_format="%Y-%m-%d").create_view("src_accidentes")

    stations = ROOT / "data/estaciones/estaciones-metereologicas.csv"
    raw = db.read_csv(str(stations), delimiter=";", header=True, all_varchar=True)
    raw.project("""* REPLACE (ALTITUD::INTEGER AS ALTITUD, LONGITUD::DOUBLE AS LONGITUD,
        LATITUD::DOUBLE AS LATITUD,
        replace(COORDENADA_X_ETRS89, ',', '.')::DOUBLE AS COORDENADA_X_ETRS89,
        replace(COORDENADA_Y_ETRS89, ',', '.')::DOUBLE AS COORDENADA_Y_ETRS89)"""
                ).create_view("src_estaciones")

    parts = TRAIN / "02-panel_distrito_hora/*.parquet"
    db.read_parquet(str(parts)).project(
        "* REPLACE (timezone('UTC', fecha_hora) AS fecha_hora)"
    ).create_view("src_panel_distrito_hora")


# ==============================================================================
# PASO 2: Definir los controles agregados
# QUÉ: Medir cobertura y frecuencias a la granularidad de cada origen.
# POR QUÉ: Dos accidentes en la misma casilla cuentan como una sola hora positiva.
# ==============================================================================
CHECKS = {
    "accidentes": [
        "SELECT count(*), min(fecha_accidente), max(fecha_accidente) FROM {}",
        "SELECT cod_distrito, count(*) FROM {} GROUP BY 1 ORDER BY 1",
        "SELECT year(fecha_accidente), count(*) FROM {} GROUP BY 1 ORDER BY 1",
    ],
    "panel_distrito_hora": [
        """SELECT count(*), count(DISTINCT cod_distrito), min(fecha_hora), max(fecha_hora),
           countif(label=1), countif(label=0), sum(num_accidentes) FROM {}""",
        """SELECT countif(precipitacion>0), countif(precipitacion=0),
           countif(precipitacion IS NULL) FROM {}""",
    ],
    "estaciones": [
        'SELECT count(*), count(DISTINCT "CÓDIGO"), count(DISTINCT "CÓDIGO_CORTO") FROM {}',
    ],
}


# ==============================================================================
# PASO 3: Materializar y contrastar los resultados
# QUÉ: Copiar sin unir ni deduplicar y repetir las consultas sobre cada origen.
# POR QUÉ: Una diferencia indica que la importación ha alterado las estadísticas.
# ==============================================================================
def import_tables(db):
    sources(db)
    for table, queries in CHECKS.items():
        db.execute(f"CREATE TABLE {table} AS SELECT * FROM src_{table}")
        relation = db.table(table)
        print(table, list(zip(relation.columns, relation.types)))
        for sql in queries:
            expected = db.execute(sql.format("src_" + table)).fetchall()
            result = db.execute(sql.format(table)).fetchall()
            if result != expected:
                raise ValueError(f"Resultados distintos para {table}: {sql}")
            print(sql.format(table), result)
        db.execute(f"DROP VIEW src_{table}")


# ==============================================================================
# PASO 4: Mostrar la proporción de nulos
# QUÉ: Resumir los campos críticos y la cobertura de las siete magnitudes.
# POR QUÉ: Los vacíos del CSV y Parquet deben conservarse al consultar DuckDB.
# ==============================================================================
def show_null_rates(db):
    fields = {
        "accidentes": ["fecha_accidente", "hora", "cod_distrito", *WEATHER],
        "panel_distrito_hora": ["fecha_hora", "cod_distrito", "label", *WEATHER],
        "estaciones": ['"CÓDIGO_CORTO"', "LONGITUD", "LATITUD"],
    }
    for table, columns in fields.items():
        counts = ", ".join(f"round(100.0 * countif({column} IS NULL) / nullif(count(*), 0), 4)"
                           for column in columns)
        rates = db.execute(f"SELECT {counts} FROM {table}").fetchone()
        print(f"{table} (% nulos)", dict(zip(columns, rates)))


# ==============================================================================
# PASO 5: Comprobar la clave y la interpretación horaria
# QUÉ: Validar el calendario local y la relación entre etiqueta y recuento.
# POR QUÉ: La hora repetida en otoño debe seguir representando dos instantes.
# ==============================================================================
def validate_panel(db):
    rows, keys, invalid = db.execute("""
        SELECT count(*), count(DISTINCT (cod_distrito, fecha_hora)),
               countif(cod_distrito IS NULL OR fecha_hora IS NULL
                       OR hour(fecha_hora) IS DISTINCT FROM hora_del_dia
                       OR isodow(fecha_hora) IS DISTINCT FROM dia_semana
                       OR month(fecha_hora) IS DISTINCT FROM mes
                       OR year(fecha_hora) IS DISTINCT FROM anio
                       OR num_accidentes IS NULL OR num_accidentes < 0
                       OR label IS DISTINCT FROM (num_accidentes > 0)::INTEGER)
        FROM panel_distrito_hora""").fetchone()
    if not rows or rows != keys or invalid:
        raise ValueError("Panel vacío o con claves, horas o etiquetas inconsistentes")


# ==============================================================================
# PASO 6: Incorporar calidad de las publicaciones por estación
# QUÉ: Guardar el agregado existente con su granularidad y tipos explícitos.
# POR QUÉ: El catálogo de estaciones y el panel horario no contienen estos estados.
# ==============================================================================
def import_quality(db):
    states = ("validas", "ausentes", "no_finitas", "no_numericas", "anomalas", "rechazadas")
    types = dict.fromkeys((*states, "total"), "BIGINT")
    types.update(fecha="DATE", estacion="INTEGER", variable="VARCHAR")
    table = db.read_csv(str(QUALITY), header=True, delimiter=",", dtype=types)
    table.create_view("src_calidad_estaciones")
    valid_counts = " AND ".join(f"{name} >= 0" for name in states)
    state_total = " + ".join(states)
    rows, keys, invalid = db.execute(f"""
        SELECT count(*), count(DISTINCT (fecha, estacion, variable)),
               countif((fecha IS NOT NULL AND estacion IS NOT NULL AND variable IS NOT NULL
                       AND {valid_counts} AND total = {state_total}) IS DISTINCT FROM TRUE)
        FROM src_calidad_estaciones
    """).fetchone()
    if not rows or rows != keys or invalid:
        raise ValueError("Calidad de estaciones vacía o con claves o recuentos inválidos.")
    db.execute("CREATE OR REPLACE TABLE calidad_estaciones AS SELECT * FROM src_calidad_estaciones")
    db.execute("DROP VIEW src_calidad_estaciones")
    print(f"calidad_estaciones: {rows} filas")


# ==============================================================================
# PASO 7: Publicar solo una base cerrada y validada
# QUÉ: Construir en un temporal del mismo directorio y publicar de forma atómica.
# POR QUÉ: Un error conserva la base anterior y el enlace evita pisar otra creación.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--overwrite", action="store_true", help="Reemplazar la base existente")
    mode.add_argument("--actualizar-calidad", action="store_true",
                      help="Actualizar solo calidad_estaciones en la base existente")
    args = parser.parse_args()
    if args.actualizar_calidad:
        if not DATABASE.is_file() or not QUALITY.is_file():
            parser.error("Se requieren la base DuckDB y el CSV agregado de calidad de estaciones.")
        with duckdb.connect(str(DATABASE)) as db:
            db.execute("BEGIN")
            import_quality(db)
            db.execute("COMMIT")
        return
    if DATABASE.exists() and not args.overwrite:
        parser.error("La base ya existe. Para regenerarla utiliza --overwrite.")
    with TemporaryDirectory(dir=PROCESSED) as folder:
        temp = Path(folder) / DATABASE.name
        with duckdb.connect(str(temp)) as db:
            db.execute("SET TimeZone='Europe/Madrid'")
            import_tables(db)
            validate_panel(db)
            show_null_rates(db)
            if QUALITY.is_file():
                import_quality(db)
        if args.overwrite:
            os.replace(temp, DATABASE)
        else:
            os.link(temp, DATABASE)
    print(DATABASE)


if __name__ == "__main__":
    main()
