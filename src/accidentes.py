"""Consolidación de los registros originales en un accidente por expediente."""
from pyspark.sql import DataFrame, functions as F

ACCIDENT_FIELDS = [
    "fecha", "hora", "cod_distrito", "distrito", "tipo_accidente",
    "estado_meteorológico", "coordenada_x_utm", "coordenada_y_utm",
]


def consolidar_accidentes(raw: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Un expediente por fila; los atributos contradictorios quedan nulos."""
    raw = raw.select(*[F.col(c).alias(c.lstrip("\ufeff")) for c in raw.columns])
    raw = raw.withColumn("num_expediente", F.trim("num_expediente"))
    invalidos = raw.filter(F.col("num_expediente").isNull() | (F.col("num_expediente") == ""))
    raw = raw.filter(F.col("num_expediente").isNotNull() & (F.col("num_expediente") != ""))
    aggregations = [F.count(F.lit(1)).alias("registros_implicados")]
    for field in ACCIDENT_FIELDS:
        value = F.when(F.trim(F.col(field)).isin("", "NULL"), None).otherwise(F.trim(F.col(field)))
        aggregations.extend([
            F.sort_array(F.collect_set(value)).alias(f"_valores_{field}"),
        ])
    grouped = raw.groupBy("num_expediente").agg(*aggregations)
    for field in ACCIDENT_FIELDS:
        values = F.col(f"_valores_{field}")
        grouped = (grouped.withColumn(f"conflicto_{field}", F.size(values) > 1)
                   .withColumn(field, F.when(F.size(values) == 1, F.element_at(values, 1)))
                   .drop(f"_valores_{field}"))
    grouped = grouped.withColumn("fecha_accidente", F.to_date("fecha", "dd/MM/yyyy"))
    # Las horas de los CSV tienen hora sin cero inicial; se acepta H:mm:ss.
    grouped = grouped.withColumn("hora_del_dia", F.regexp_extract("hora", r"^(\d{1,2}):", 1).cast("int"))
    grouped = grouped.withColumn("minuto_del_dia", F.regexp_extract("hora", r"^\d{1,2}:(\d{2}):", 1).cast("int"))
    grouped = grouped.withColumn("segundo_del_dia", F.regexp_extract("hora", r"^\d{1,2}:\d{2}:(\d{2})$", 1).cast("int"))
    valid_time = ((F.col("hora_del_dia").between(0, 23)) & (F.col("minuto_del_dia").between(0, 59)) & (F.col("segundo_del_dia").between(0, 59)))
    grouped = grouped.withColumn("hora_referencia", F.when(valid_time, F.to_timestamp(F.concat_ws(" ", F.date_format("fecha_accidente", "yyyy-MM-dd"), F.format_string("%02d:00:00", F.col("hora_del_dia"))))))
    return grouped, invalidos


