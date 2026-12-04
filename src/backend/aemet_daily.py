"""Limpieza y agregación distrital de climatología diaria AEMET en Spark."""
from pyspark.sql import functions as F

# Se conserva el nombre técnico y se añade la granularidad para no confundir horas.
VARIABLES = ['tmed', 'tmin', 'tmax', 'prec', 'velmedia', 'racha', 'sol',
             'hrmedia', 'hrmin', 'hrmax', 'presmax', 'presmin']
VALUES = [f'aemet_{name}_diaria' for name in VARIABLES]
KEYS = ['cod_distrito', 'fecha_accidente']


# ==============================================================================
# PASO 1: Comprobar una clave antes y después de las uniones
# QUÉ: Rechazar claves repetidas o nulas en dimensiones y tablas meteorológicas.
# POR QUÉ: Una unión muchos-a-muchos multiplicaría los accidentes.
# ==============================================================================
def assert_unique(frame, keys, name):
    invalid = F.lit(False)
    for key in keys:
        invalid = invalid | F.col(key).isNull()
    if frame.filter(invalid).limit(1).count():
        raise ValueError(f'{name}: clave nula.')
    if frame.groupBy(*keys).count().filter('count > 1').limit(1).count():
        raise ValueError(f'{name}: claves repetidas.')


# ==============================================================================
# PASO 2: Preparar los códigos municipales del catálogo AEMET
# QUÉ: Exigir asignación inequívoca y un código entre 1 y 21.
# POR QUÉ: No reutilizamos el mapa de estaciones de la red municipal.
# ==============================================================================
def prepare_station_map(stations):
    stations = stations.select(F.trim('indicativo').alias('indicativo'),
                               F.col('cod_distrito').cast('int').alias('cod_distrito'), 'estado')
    assert_unique(stations, ['indicativo'], 'Catálogo AEMET')
    if stations.filter(~F.col('cod_distrito').between(1, 21) | F.col('cod_distrito').isNull()
                       | (F.col('estado') != 'incluida') | F.col('estado').isNull()).limit(1).count():
        raise ValueError('El catálogo contiene estaciones fuera de la selección de Madrid.')
    return stations.drop('estado')


# ==============================================================================
# PASO 3: Convertir cadenas numéricas y preservar los códigos especiales
# QUÉ: Normalizar coma decimal, dejar nulos y crear indicadores de Ip y Acum.
# POR QUÉ: La ausencia, la traza y un cero medido tienen significados diferentes.
# ==============================================================================
def normalize_daily(raw):
    names = [column.lower() for column in raw.columns]
    if len(names) != len(set(names)):
        raise ValueError('El CSV contiene columnas duplicadas al normalizar nombres.')
    data = raw.toDF(*names)
    data = data.withColumn('fecha_accidente', F.to_date('fecha', 'yyyy-MM-dd'))
    for name in VARIABLES:
        if name not in data.columns:
            data = data.withColumn(name, F.lit(None).cast('string'))
        text = F.regexp_replace(F.trim(F.col(name)), ',', '.')
        number = F.when(text.rlike(r'^[+-]?(\d+(\.\d*)?|\.\d+)$'), text.cast('double'))
        if name == 'prec':
            number = F.when(number >= 0, number)
        number = F.when(~number.isin(float('inf'), float('-inf')), number)
        data = data.withColumn(f'aemet_{name}_diaria', number)
    data = data.withColumn('aemet_prec_ip', F.when(F.lower(F.trim('prec')) == 'ip', 1).otherwise(0))
    data = data.withColumn('aemet_prec_acum', F.when(F.lower(F.trim('prec')) == 'acum', 1).otherwise(0))
    assert_unique(data, ['indicativo', 'fecha_accidente'], 'Diarios AEMET')
    return data.select('indicativo', 'fecha_accidente', *VALUES, 'aemet_prec_ip', 'aemet_prec_acum')


# ==============================================================================
# PASO 4: Agregar las estaciones situadas dentro de cada distrito
# QUÉ: Calcular medias espaciales, número de observaciones y códigos especiales.
# POR QUÉ: La precipitación de estaciones distintas no se suma entre sí.
# ==============================================================================
def district_daily(raw, stations):
    mapping = prepare_station_map(stations)
    data = normalize_daily(raw)
    if data.join(mapping, 'indicativo', 'left_anti').limit(1).count():
        raise ValueError('Hay diarios de estaciones ajenas al catálogo de Madrid.')
    data = data.join(F.broadcast(mapping), 'indicativo', 'left')
    summary = [F.count('*').alias('aemet_n_estaciones')]
    for name in VALUES:
        summary.extend([F.avg(name).alias(name), F.count(name).alias(f'n_{name}')])
    summary.extend([F.sum('aemet_prec_ip').alias('aemet_n_prec_ip'),
                    F.sum('aemet_prec_acum').alias('aemet_n_prec_acum')])
    result = data.groupBy(*KEYS).agg(*summary)
    assert_unique(result, KEYS, 'Meteorología distrito-día')
    result.printSchema()
    result.orderBy(*KEYS).show(3, truncate=False)
    return result


# ==============================================================================
# PASO 5: Unir sin filtrar los accidentes que carecen de clima o distrito
# QUÉ: Hacer una unión izquierda y contrastar recuentos y expedientes únicos.
# POR QUÉ: La tabla alternativa debe conservar una fila por accidente consolidado.
# ==============================================================================
def join_accidents(accidents, weather):
    assert_unique(accidents, ['num_expediente'], 'Accidentes consolidados')
    assert_unique(weather, KEYS, 'Meteorología distrito-día')
    before = accidents.count()
    joined = accidents.join(weather, KEYS, 'left')
    if joined.count() != before:
        raise ValueError('La unión con AEMET cambió el número de accidentes.')
    return joined


# ==============================================================================
# PASO 6: Construir las casillas distrito-día dentro del periodo declarado
# QUÉ: Crear ceros para días sin registros e incorporar el clima independiente.
# POR QUÉ: Un dataset que solo contiene accidentes no sirve para estimar su presencia.
# ==============================================================================
def make_daily_panel(spark, accidents, weather, districts, start, end):
    days = spark.range((end-start).days + 1)
    days = days.select(F.date_add(F.lit(start), F.col('id').cast('int')).alias('fecha_accidente'))
    grid = days.crossJoin(F.broadcast(districts))
    included = accidents.filter(F.col('fecha_accidente').between(start, end))
    included = included.join(districts.select('cod_distrito'), 'cod_distrito', 'inner')
    counts = included.groupBy(*KEYS).agg(F.count('*').alias('num_accidentes'))
    panel = grid.join(counts, KEYS, 'left').fillna(0, subset=['num_accidentes'])
    panel = panel.withColumn('label', (F.col('num_accidentes') > 0).cast('int'))
    panel = panel.withColumn('anio', F.year('fecha_accidente'))
    panel = panel.withColumn('mes', F.month('fecha_accidente'))
    panel = panel.withColumn('dia_semana', F.pmod(F.dayofweek('fecha_accidente')+5, F.lit(7))+1)
    panel = panel.join(weather, KEYS, 'left')
    assert_unique(panel, KEYS, 'Panel alternativo distrito-día')
    expected = included.count()
    actual = panel.agg(F.sum('num_accidentes')).first()[0]
    if actual != expected or panel.count() != ((end-start).days+1)*districts.count():
        raise ValueError('El panel diario no reconcilia accidentes o casillas.')
    return panel, expected
