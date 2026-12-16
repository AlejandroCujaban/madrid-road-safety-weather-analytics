"""Consultas de lectura del dashboard sobre la misma base que el asistente."""
from contextlib import closing

from eda_ayuntamiento import WEATHER
from src.sql_safety import conectar


# ==============================================================================
# PASO 1: Consultar resúmenes con el calendario de Madrid
# QUÉ: Agregar directamente el panel por fecha y distrito.
# POR QUÉ: Así cada consulta utiliza la copia vigente, igual que el asistente.
# ==============================================================================
def query_frame(sql, params=()):
    with closing(conectar()) as db:
        return db.execute(sql, params).df()


def daily_summary():
    measured = ' OR '.join(f'isfinite({column})' for column in WEATHER)
    return query_frame(f"""
        SELECT CAST(fecha_hora::DATE AS VARCHAR) AS fecha, distrito,
               count(*) AS franjas, sum(num_accidentes)::BIGINT AS accidentes,
               sum(label)::BIGINT AS positivas, coalesce(countif({measured}), 0)::BIGINT AS medicion
        FROM panel_distrito_hora GROUP BY 1, 2 ORDER BY 1, 2
    """)


def rain_by_day(start, end, districts):
    return query_frame("""
        SELECT CAST(fecha_hora::DATE AS VARCHAR) AS fecha, distrito,
               CASE WHEN precipitacion IS NULL THEN 'Sin medición'
                    WHEN precipitacion > 0 THEN 'Más de 0 mm'
                    WHEN precipitacion = 0 THEN '0 mm'
                    ELSE 'Valor inválido' END AS estado,
               count(*) AS franjas, sum(num_accidentes)::BIGINT AS accidentes,
               sum(label)::BIGINT AS positivas
        FROM panel_distrito_hora
        WHERE fecha_hora::DATE BETWEEN ?::DATE AND ?::DATE AND distrito IN (SELECT unnest(?))
        GROUP BY 1, 2, 3
    """, [start, end, districts])


# ==============================================================================
# PASO 2: Leer observaciones sin perder el instante absoluto
# QUÉ: Filtrar nombres o códigos con parámetros y conservar las horas de otoño.
# POR QUÉ: El mapa y el contraste de predicción comparten el mismo panel.
# ==============================================================================
def district_counts(start, end, districts, weekdays, hours, daily):
    group = 'instante, distrito' if daily else 'distrito'
    instant = "strftime(timezone('UTC', fecha_hora), '%Y-%m-%dT%H:%M:%SZ') AS instante,"
    return query_frame(f"""
        SELECT {instant if daily else ''} distrito, sum(num_accidentes)::BIGINT AS accidentes
        FROM panel_distrito_hora
        WHERE fecha_hora::DATE BETWEEN ?::DATE AND ?::DATE
          AND distrito IN (SELECT unnest(?))
          AND dia_semana - 1 IN (SELECT unnest(?)) AND hora_del_dia IN (SELECT unnest(?))
        GROUP BY {group} ORDER BY {group}
    """, [start, end, districts, weekdays, hours])


def observed_rows(districts, date):
    return query_frame("""
        SELECT cod_distrito, epoch(fecha_hora)::BIGINT AS instante, num_accidentes AS accidentes
        FROM panel_distrito_hora WHERE fecha_hora::DATE = ?::DATE
          AND cod_distrito IN (SELECT unnest(?))
    """, [date, districts])


def weather_rows(districts, first, last):
    return query_frame(f"""
        SELECT cod_distrito, epoch(fecha_hora)::BIGINT AS instante, {', '.join(WEATHER)}
        FROM panel_distrito_hora WHERE fecha_hora BETWEEN to_timestamp(?) AND to_timestamp(?)
          AND cod_distrito IN (SELECT unnest(?))
    """, [first, last, districts])


# ==============================================================================
# PASO 3: Leer catálogo y calidad de estación
# QUÉ: Consultar metadatos y agregados publicados en tablas distintas.
# POR QUÉ: Las mediciones por distrito no permiten reconstruir incidencias por estación.
# ==============================================================================
def stations():
    return query_frame('SELECT "CÓDIGO_CORTO"::INTEGER AS estacion, ESTACION AS nombre, '
                       'LONGITUD AS longitude, LATITUD AS latitude FROM estaciones')


def quality_available():
    return bool(query_frame("SELECT count(*) AS n FROM information_schema.tables "
                            "WHERE table_schema='main' AND table_name='calidad_estaciones'").n.iloc[0])


def station_quality(start=None, end=None):
    return query_frame("""
        SELECT CAST(fecha AS VARCHAR) AS fecha, * EXCLUDE(fecha) FROM calidad_estaciones
        WHERE (? IS NULL OR fecha >= ?::DATE) AND (? IS NULL OR fecha <= ?::DATE)
    """, [start, start, end, end])
