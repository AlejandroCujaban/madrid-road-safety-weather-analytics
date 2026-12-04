"""Reconstrucción retrospectiva horaria a partir de campos originales AEMET."""
from datetime import datetime
from zoneinfo import ZoneInfo

from pyspark.sql import functions as F

from aemet_daily import assert_unique, prepare_station_map

ZONE = ZoneInfo('Europe/Madrid')
VALUES = ['tmed', 'tmin', 'tmax', 'prec', 'velmedia', 'racha', 'sol',
          'hrMedia', 'hrMin', 'hrMax', 'presMax', 'presMin', 'pintMax']
KEYS = ['cod_distrito', 'fecha_hora']


# ==============================================================================
# PASO 1: Crear todas las horas físicas de los años completos
# QUÉ: Cruzar el calendario con los distritos del catálogo independiente AEMET.
# POR QUÉ: La ausencia de mediciones o accidentes no puede eliminar horas.
# ==============================================================================
def calendar(spark, stations, first_year, last_year):
    if first_year > last_year:
        raise ValueError('El año inicial debe ser anterior o igual al final.')
    mapping = prepare_station_map(stations)
    assert_unique(mapping, ['cod_distrito'], 'Una estación AEMET por distrito')
    names = stations.select('indicativo', 'distrito')
    mapping = mapping.join(names, 'indicativo')
    start = int(datetime(first_year, 1, 1, tzinfo=ZONE).timestamp())
    end = int(datetime(last_year + 1, 1, 1, tzinfo=ZONE).timestamp())
    hours = spark.range(start, end, 3600)
    hours = hours.select(F.timestamp_seconds('id').alias('fecha_hora'))
    result = hours.crossJoin(F.broadcast(mapping))
    result.printSchema()
    print(f'Horas esperadas: {(end - start) // 3600 * mapping.count()}', flush=True)
    return result


# ==============================================================================
# PASO 2: Conservar las columnas y códigos de la fuente diaria
# QUÉ: Añadir únicamente la fecha de unión y comprobar unicidad por estación-día.
# POR QUÉ: Ip, Acum, Varias y valores ausentes siguen siendo auditables.
# ==============================================================================
def prepare_daily(raw):
    required = {'fecha', 'indicativo', 'pintMax', 'horaPIntMax'}
    if not required.issubset(raw.columns):
        raise ValueError(f'Faltan campos originales AEMET: {sorted(required - set(raw.columns))}')
    data = raw.withColumn('_fecha', F.to_date('fecha', 'yyyy-MM-dd'))
    assert_unique(data, ['indicativo', '_fecha'], 'Diarios originales AEMET')
    data.select('fecha', 'indicativo', 'pintMax', 'horaPIntMax').show(3, truncate=False)
    return data


# ==============================================================================
# PASO 3: Situar cada pico en su hora física UTC
# QUÉ: Usar la fecha de la fuente y horaPIntMax para identificar la franja del pico.
# POR QUÉ: Las horas AEMET están en UTC y Madrid cambia su offset en verano.
# ==============================================================================
def rainfall_peaks(daily):
    time = F.trim('horaPIntMax')
    valid_time = time.rlike(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    text = F.regexp_replace(F.trim('pintMax'), ',', '.')
    intensity = F.when(text.rlike(r'^\d+(\.\d+)?$'), text.cast('double'))
    peaks = daily.filter(valid_time).withColumn('_intensidad', intensity)
    peaks = peaks.filter(F.col('_intensidad') > 0)
    stamp = F.concat_ws(' ', F.col('fecha'), time)
    # El offset explícito evita interpretar la hora de AEMET como hora de Madrid.
    peaks = peaks.withColumn('_pico', F.to_timestamp(F.concat(stamp, F.lit('+00:00')),
                                                  'yyyy-MM-dd HH:mmXXX'))
    peaks = peaks.withColumn('_pico', F.date_trunc('hour', '_pico'))
    return peaks.select('indicativo', '_pico', '_intensidad')


# ==============================================================================
# PASO 4: Extender el pico durante tres franjas horarias
# QUÉ: Aplicar 50 %, 100 % y 50 % en la hora anterior, central y posterior.
# POR QUÉ: Es el supuesto acordado para reconstruir lluvia con información diaria.
# ==============================================================================
def spread_rain(peaks):
    offsets = peaks.sparkSession.createDataFrame([(-1, .5), (0, 1.), (1, .5)],
                                                '_desfase int, _peso double')
    rain = peaks.crossJoin(F.broadcast(offsets))
    seconds = F.unix_timestamp('_pico') + F.col('_desfase') * 3600
    rain = rain.withColumn('fecha_hora', F.timestamp_seconds(seconds))
    rain = rain.withColumn('pintMax', F.col('_intensidad') * F.col('_peso'))
    # Dos episodios próximos pueden solaparse. El máximo respeta sus picos.
    return rain.groupBy('indicativo', 'fecha_hora').agg(F.max('pintMax').alias('pintMax'))


# ==============================================================================
# PASO 5: Unir contexto diario y lluvia reconstruida a todas las horas
# QUÉ: Repetir los campos diarios y sustituir pintMax por su reconstrucción horaria.
# POR QUÉ: prec conserva el total diario y sol las horas de insolación de la fuente.
# ==============================================================================
def build_panel(hours, daily):
    context = daily.drop('pintMax', 'fecha')
    hours = hours.withColumn('_fecha', F.to_date('fecha_hora'))
    panel = hours.join(context, ['indicativo', '_fecha'], 'left')
    rain = spread_rain(rainfall_peaks(daily))
    panel = panel.join(rain, ['indicativo', 'fecha_hora'], 'left')
    # El equipo acepta cero incluso sin hora única o sin observación disponible.
    panel = panel.fillna(0., subset=['pintMax'])
    panel = panel.withColumn('fecha', F.col('_fecha').cast('string')).drop('_fecha')
    columns = [c for c in daily.columns if c != '_fecha']
    return panel.select('fecha_hora', 'cod_distrito', 'distrito', *columns)
