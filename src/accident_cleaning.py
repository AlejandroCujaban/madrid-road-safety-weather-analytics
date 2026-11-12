"""Clean person-level accident records and summarise them per accident.

Only the accident files are used; weather is out of scope here.
Category groupings and the severity scale are documented in
`docs/accident_preprocessing.md`.
"""
from pyspark.sql import Column, DataFrame, functions as F

SOURCE_COLUMNS = [
    "num_expediente", "fecha", "hora", "localizacion", "numero", "cod_distrito", "distrito",
    "tipo_accidente", "estado_meteorológico", "tipo_vehiculo", "tipo_persona", "rango_edad",
    "sexo", "cod_lesividad", "lesividad", "coordenada_x_utm", "coordenada_y_utm",
    "positiva_alcohol", "positiva_droga",
]

# Values that mean "no value" in the sources: "NULL" until 2023, empty since 2024.
MISSING_MARKERS = ["", "NULL"]

# Approximate extent of the municipality of Madrid in UTM zone 30 (metres).
X_RANGE = (420_000.0, 460_000.0)
Y_RANGE = (4_460_000.0, 4_500_000.0)

WEATHER_GROUPS = {
    "Despejado": "despejado",
    "Nublado": "nublado",
    "Lluvia débil": "lluvia",
    "LLuvia intensa": "lluvia",
    "Nevando": "nieve_granizo",
    "Granizando": "nieve_granizo",
    "Se desconoce": "desconocido",
}

VEHICLE_GROUPS = {
    "Turismo": "turismo", "Todo terreno": "turismo",
    "Cuadriciclo ligero": "turismo", "Cuadriciclo no ligero": "turismo",
    "Motocicleta hasta 125cc": "motocicleta", "Motocicleta > 125cc": "motocicleta",
    "Moto de tres ruedas hasta 125cc": "motocicleta", "Moto de tres ruedas > 125cc": "motocicleta",
    "Ciclomotor": "ciclomotor", "Ciclomotor de dos ruedas L1e-B": "ciclomotor",
    "Ciclomotor de tres ruedas": "ciclomotor", "Ciclo de motor L1e-A": "ciclomotor",
    "Bicicleta": "bici_vmp", "Bicicleta EPAC (pedaleo asistido)": "bici_vmp", "Ciclo": "bici_vmp",
    "VMU eléctrico": "bici_vmp", "Patinete": "bici_vmp", "Patinete no eléctrico": "bici_vmp",
    "Autobús": "autobus", "Autobús articulado": "autobus", "Autobus EMT": "autobus",
    "Autobús articulado EMT": "autobus", "Microbús <= 17 plazas": "autobus",
    "Furgoneta": "furgoneta_camion", "Camión rígido": "furgoneta_camion",
    "Tractocamión": "furgoneta_camion", "Vehículo articulado": "furgoneta_camion",
    "Semiremolque": "furgoneta_camion", "Remolque": "furgoneta_camion",
    "Autocaravana": "furgoneta_camion",
    "Otros vehículos con motor": "otros", "Otros vehículos sin motor": "otros",
    "Maquinaria de obras": "otros", "Maquinaria agrícola": "otros", "Tren/metro": "otros",
    "Tranvía": "otros", "Ambulancia SAMUR": "otros", "Camión de bomberos": "otros",
    "Caravana": "otros",
    "Sin especificar": "desconocido",
}
VEHICLE_GROUP_NAMES = ["turismo", "motocicleta", "ciclomotor", "bici_vmp", "autobus",
                       "furgoneta_camion", "otros", "desconocido"]

PERSON_GROUPS = {
    "Conductor": "conductor", "Pasajero": "pasajero",
    "Peatón": "peaton", "Peatón (atropello sc)": "peaton",
}

AGE_GROUPS = {
    "Menor de 5 años": "menor_18", "De 6 a 9 años": "menor_18", "De 10 a 14 años": "menor_18",
    "De 15 a 17 años": "menor_18", "De 18 a 20 años": "18_24", "De 21 a 24 años": "18_24",
    "De 25 a 29 años": "25_34", "De 30 a 34 años": "25_34", "De 35 a 39 años": "35_44",
    "De 40 a 44 años": "35_44", "De 45 a 49 años": "45_54", "De 50 a 54 años": "45_54",
    "De 55 a 59 años": "55_64", "De 60 a 64 años": "55_64", "De 65 a 69 años": "65_74",
    "De 70 a 74 años": "65_74", "Más de 74 años": "75_mas", "Desconocido": "desconocido",
}

# DGT-style severity from cod_lesividad. 77 ("Se desconoce") and blanks stay null.
SEVERITY_LEVELS = {14: 0, 7: 1, 6: 1, 5: 1, 1: 1, 2: 1, 3: 2, 4: 3}
SEVERITY_NAMES = {0: "ileso", 1: "leve", 2: "grave", 3: "fallecido"}

ACCIDENT_FIELDS = ["fecha_accidente", "hora", "cod_distrito", "distrito", "tipo_accidente",
                   "estado_meteorológico", "coordenada_x_utm", "coordenada_y_utm"]


def _map(column: Column, mapping: dict) -> Column:
    """Map values with a literal dictionary; unmapped values become null."""
    expr = F.create_map(*[F.lit(v) for pair in mapping.items() for v in pair])
    return F.element_at(expr, column)


NUMBER_PATTERN = r"^-?\d+([.,]\d+)?$"
NUMERIC_COLUMNS = ["cod_distrito", "cod_lesividad", "coordenada_x_utm", "coordenada_y_utm"]


def _to_number(column: Column, data_type: str) -> Column:
    """Cast only well-formed numbers; anything else (e.g. '#¡VALOR!') becomes null.

    Spark 4 raises on malformed casts and Spark 3.5 returns null; this keeps both equal.
    """
    return F.when(column.rlike(NUMBER_PATTERN),
                  F.regexp_replace(column, ",", ".").cast(data_type))


def malformed_numbers(raw: DataFrame) -> dict:
    """Count non-empty values in numeric columns that are not numbers."""
    df = normalize_missing(raw)
    row = df.agg(*[F.sum((F.col(c).isNotNull() & ~F.col(c).rlike(NUMBER_PATTERN)).cast("int")).alias(c)
                   for c in NUMERIC_COLUMNS]).first()
    return {c: row[c] or 0 for c in NUMERIC_COLUMNS}


def _coordinate(name: str, low: float, high: float) -> Column:
    # 2026 uses a decimal comma ("442386,41"); earlier years are integers.
    value = _to_number(F.col(name), "double")
    return F.when(value.between(low, high), value)


def normalize_missing(raw: DataFrame) -> DataFrame:
    """Strip the BOM from column names, trim values and turn missing markers into nulls."""
    raw = raw.select(*[F.col(f"`{c}`").alias(c.lstrip("﻿")) for c in raw.columns])
    missing = [c for c in SOURCE_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError(f"Faltan columnas en los accidentes: {missing}")
    return raw.select(*[
        F.when(F.trim(F.col(f"`{c}`")).isin(MISSING_MARKERS), None)
         .otherwise(F.trim(F.col(f"`{c}`"))).alias(c)
        for c in SOURCE_COLUMNS
    ])


def clean_people(raw: DataFrame) -> DataFrame:
    """Return one typed row per person involved, with grouped categories."""
    df = normalize_missing(raw)
    hour_text = F.lpad(F.col("hora"), 8, "0")
    severity = _map(_to_number(F.col("cod_lesividad"), "int"), SEVERITY_LEVELS)
    in_range = (F.col("_x").isNotNull() & F.col("_y").isNotNull())
    df = (df
          .withColumn("fecha_accidente", F.to_date("fecha", "dd/MM/yyyy"))
          # Local wall-clock time without zone, so DST changes cannot shift it.
          .withColumn("fecha_hora", F.to_timestamp_ntz(
              F.concat_ws(" ", F.col("fecha"), hour_text), F.lit("dd/MM/yyyy HH:mm:ss")))
          .withColumn("cod_distrito", _to_number(F.col("cod_distrito"), "int"))
          .withColumn("cod_lesividad", _to_number(F.col("cod_lesividad"), "int"))
          .withColumn("_x", _coordinate("coordenada_x_utm", *X_RANGE))
          .withColumn("_y", _coordinate("coordenada_y_utm", *Y_RANGE))
          # A point is only valid when both coordinates are in range.
          .withColumn("coordenada_x_utm", F.when(in_range, F.col("_x")))
          .withColumn("coordenada_y_utm", F.when(in_range, F.col("_y")))
          .drop("_x", "_y", "fecha", "localizacion", "numero")
          .withColumn("meteo_grupo", _map(F.col("estado_meteorológico"), WEATHER_GROUPS))
          .withColumn("vehiculo_grupo", _map(F.col("tipo_vehiculo"), VEHICLE_GROUPS))
          .withColumn("persona_grupo", _map(F.col("tipo_persona"), PERSON_GROUPS))
          .withColumn("edad_grupo", _map(F.col("rango_edad"), AGE_GROUPS))
          .withColumn("gravedad_nivel", severity)
          .withColumn("gravedad", _map(severity, SEVERITY_NAMES))
          .withColumn("alcohol_positivo", F.when(F.col("positiva_alcohol") == "S", True)
                      .when(F.col("positiva_alcohol") == "N", False))
          # The source only records positives ("1"); a null is not a negative.
          .withColumn("droga_positivo", F.when(F.col("positiva_droga") == "1", True)))
    return add_time_features(df)


def add_time_features(df: DataFrame) -> DataFrame:
    weekday = (F.dayofweek("fecha_accidente") + 5) % 7 + 1  # 1 = Monday ... 7 = Sunday
    return (df.withColumn("anio", F.year("fecha_accidente"))
              .withColumn("mes", F.month("fecha_accidente"))
              .withColumn("dia_semana", weekday)
              .withColumn("fin_de_semana", weekday >= 6)
              .withColumn("hora_del_dia", F.hour("fecha_hora")))


def unmapped_values(people: DataFrame) -> dict:
    """Source values that exist but have no group: they would silently become null."""
    checks = {"estado_meteorológico": "meteo_grupo", "tipo_vehiculo": "vehiculo_grupo",
              "tipo_persona": "persona_grupo", "rango_edad": "edad_grupo",
              "cod_lesividad": "gravedad_nivel"}
    result = {}
    for source, grouped in checks.items():
        rows = (people.filter(F.col(source).isNotNull() & F.col(grouped).isNull())
                .select(source).distinct().collect())
        values = sorted(str(r[0]) for r in rows)
        if source == "cod_lesividad":
            values = [v for v in values if v != "77"]  # explicit "unknown", null by design
        if values:
            result[source] = values
    return result


def summarize_accidents(people: DataFrame) -> DataFrame:
    """One row per num_expediente. Accident fields that disagree are set to null."""
    is_driver = F.col("persona_grupo") == "conductor"
    aggs = [F.count(F.lit(1)).alias("n_implicados")]
    aggs += [F.sort_array(F.collect_set(c)).alias(f"_v_{c}") for c in ACCIDENT_FIELDS]
    aggs += [F.sum(F.when(F.col("persona_grupo") == g, 1).otherwise(0)).alias(name)
             for g, name in (("conductor", "n_conductores"), ("pasajero", "n_pasajeros"),
                             ("peaton", "n_peatones"))]
    # Each vehicle has one driver, so drivers by vehicle group count vehicles.
    # Pedestrian rows carry the vehicle that hit them and are not counted.
    aggs += [F.sum(F.when(is_driver & (F.col("vehiculo_grupo") == g), 1).otherwise(0)).alias(f"n_vehiculos_{g}")
             for g in VEHICLE_GROUP_NAMES]
    aggs += [F.max("gravedad_nivel").alias("gravedad_max_nivel"),
             F.count("gravedad_nivel").alias("n_gravedad_conocida"),
             F.max(F.col("alcohol_positivo").cast("int")).alias("_alcohol"),
             F.max(F.col("droga_positivo").cast("int")).alias("_droga")]
    acc = people.groupBy("num_expediente").agg(*aggs)
    for c in ACCIDENT_FIELDS:
        acc = (acc.withColumn(f"conflicto_{c}", F.size(f"_v_{c}") > 1)
                  .withColumn(c, F.when(F.size(f"_v_{c}") == 1, F.element_at(f"_v_{c}", 1)))
                  .drop(f"_v_{c}"))
    vehicles = [F.col(f"n_vehiculos_{g}") for g in VEHICLE_GROUP_NAMES]
    acc = (acc
           .withColumn("n_vehiculos", sum(vehicles[1:], vehicles[0]))
           .withColumn("hay_peaton", F.col("n_peatones") > 0)
           .withColumn("hay_moto_ciclomotor", (F.col("n_vehiculos_motocicleta") + F.col("n_vehiculos_ciclomotor")) > 0)
           .withColumn("hay_bici_vmp", F.col("n_vehiculos_bici_vmp") > 0)
           .withColumn("hay_vehiculo_pesado", (F.col("n_vehiculos_autobus") + F.col("n_vehiculos_furgoneta_camion")) > 0)
           .withColumn("gravedad_max", _map(F.col("gravedad_max_nivel"), SEVERITY_NAMES))
           # Worst known severity; null when no one's severity is known.
           .withColumn("grave_o_fallecido", F.when(F.col("n_gravedad_conocida") > 0, F.col("gravedad_max_nivel") >= 2))
           # Any positive -> True; otherwise any negative -> False; otherwise null.
           .withColumn("alcohol_positivo", F.col("_alcohol") == 1)
           .withColumn("droga_positivo", F.when(F.col("_droga") == 1, True))
           .drop("_alcohol", "_droga")
           .withColumn("meteo_grupo", _map(F.col("estado_meteorológico"), WEATHER_GROUPS))
           .withColumn("fecha_hora", F.to_timestamp_ntz(
               F.concat_ws(" ", F.date_format("fecha_accidente", "yyyy-MM-dd"), F.lpad("hora", 8, "0")),
               F.lit("yyyy-MM-dd HH:mm:ss"))))
    return add_time_features(acc)
