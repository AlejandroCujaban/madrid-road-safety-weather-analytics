"""Probabilidades horarias de un día completo, con los modelos ya guardados."""
import json
import math
import sqlite3

import pandas as pd
from dashboard_prediction import (LIMITS, ROOT, PREDICTION_LOCK, prediction_resources,
                                  scenario_row, saved_thresholds)
from dashboard_geography import MAP_DATA
from project_paths import AYUNTAMIENTO


# ==============================================================================
# PASO 1: Generar horas físicas sin inventar ni fusionar cambios de hora
# QUÉ: Construir las 23, 24 o 25 casillas del día en Europe/Madrid.
# POR QUÉ: Dos horas de otoño tienen el mismo reloj pero son instantes distintos.
# ==============================================================================
def day_scenarios(district, date):
    base = scenario_row(district, date, 12, {})
    start = pd.Timestamp(str(date)[:10]).tz_localize('Europe/Madrid')
    hours = pd.date_range(start, start + pd.DateOffset(days=1), freq='h', inclusive='left')
    rows = []
    for hour in hours:
        row = dict(base, instante=int(hour.timestamp()), hora=hour.strftime('%H:%M %z'),
                   hora_del_dia=hour.hour)
        rows.append(row)
    return rows


# ==============================================================================
# PASO 1B: Normalizar una selección de hasta 21 distritos sin repetir casillas
# QUÉ: Aceptar uno o varios códigos y construir sus claves distrito-hora.
# POR QUÉ: La hora por sí sola ya no identifica una predicción de varios distritos.
# ==============================================================================
def district_selection(value):
    values = value if isinstance(value, (list, tuple)) else [value]
    catalog = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    if not values or any(str(code) not in catalog for code in values):
        raise ValueError('Selecciona al menos un distrito válido.')
    return sorted(set(int(code) for code in values))


def row_key(row):
    return int(row['cod_distrito']), int(row['instante'])


# ==============================================================================
# PASO 2: Leer observaciones históricas solo para el contraste posterior
# QUÉ: Consultar todas las horas del distrito con una única lectura del agregado.
# POR QUÉ: Un día sin filas no implica cero accidentes ni debe alimentar las features.
# ==============================================================================
def observed_day(district, date, source=MAP_DATA):
    if not source.exists():
        return {}
    catalog = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as connection:
        frame = pd.read_sql_query('SELECT instante, accidentes FROM horas WHERE fecha = ? AND distrito = ?',
                                  connection, params=[date, catalog[str(district)]])
    epochs = pd.to_datetime(frame.instante, utc=True).map(lambda value: int(value.timestamp()))
    if epochs.duplicated().any():
        raise ValueError('Hay horas duplicadas en el resultado histórico.')
    return dict(zip(epochs, frame.accidentes.astype(int)))


# ==============================================================================
# PASO 3: Consultar meteorología independiente únicamente en modo retrospectivo
# QUÉ: Leer hasta 525 casillas de los distritos elegidos en el panel guardado.
# POR QUÉ: El modo anticipado de calendario no debe consultar mediciones futuras.
# ==============================================================================
def historical_weather(spark, district, rows):
    from pyspark.sql import functions as F
    panel = spark.read.parquet(str(AYUNTAMIENTO / '02-panel_distrito_hora'))
    panel = panel.where(F.col('cod_distrito').isin(district_selection(district)))
    panel = panel.withColumn('instante', F.unix_seconds('fecha_hora'))
    selected = panel.where(F.col('instante').between(rows[0]['instante'], rows[-1]['instante']))
    selected = selected.select('cod_distrito', 'instante', *LIMITS)
    selected.show(5, truncate=False)
    values = selected.limit(len(rows) + 1).collect()  # Acotada: hasta 21 distritos y 25 horas.
    if not values:
        raise ValueError('No hay meteorología histórica para ese día. Usa solo calendario.')
    result = {(row.cod_distrito, row.instante): row.asDict() for row in values}
    if len(result) != len(values) or len(values) > len(rows):
        raise ValueError('La meteorología contiene claves horarias duplicadas.')
    return result


def add_weather(rows, measurements):
    for row in rows:
        row['imputadas'] = []
        for name, (low, high) in LIMITS.items():
            value = measurements.get(row_key(row), measurements.get(row['instante'], {})).get(name)
            if value is None or not math.isfinite(float(value)) or not low <= float(value) <= high:
                value = None
                row['imputadas'].append(name)
            row[name] = None if value is None else float(value)


# ==============================================================================
# PASO 4: Puntuar el día en una transformación por modelo
# QUÉ: Conservar la clave temporal junto a cada probabilidad calculada.
# POR QUÉ: No ejecutar una consulta Spark separada por cada hora ni sumar probabilidades.
# ==============================================================================
def score_day(spark, models, rows, with_weather):
    from pyspark.ml.functions import vector_to_array
    schema = 'instante long, cod_distrito int, hora_del_dia int, dia_semana int, mes int, '
    schema += ', '.join(name + ' double' for name in LIMITS)
    frame = spark.createDataFrame(rows, schema=schema)
    frame.printSchema()
    frame.show(5, truncate=False)
    predictions = {}
    names = ['calendario', 'meteorologia'] if with_weather else ['calendario']
    for name, model in zip(names, models):
        scored = model.transform(frame).select('cod_distrito', 'instante', vector_to_array('probability')[1].alias('p'))
        values = scored.limit(len(rows) + 1).collect()  # Hasta 525 claves, nunca el panel completo.
        probabilities = {(row.cod_distrito, row.instante): float(row.p) for row in values}
        if set(probabilities) != {row_key(row) for row in rows} or len(values) != len(rows):
            raise ValueError('Las probabilidades no cubren las claves distrito-hora una a una.')
        if any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities.values()):
            raise ValueError('El modelo devolvió probabilidades inválidas.')
        predictions[name] = probabilities
    return predictions


# ==============================================================================
# PASO 5: Comparar cada decisión con su hora observada sin imputar etiquetas
# QUÉ: Añadir decisiones y aciertos con los umbrales ya guardados.
# POR QUÉ: Una observación ausente queda pendiente, nunca se convierte en cero.
# ==============================================================================
def day_comparison(rows, predictions, observed, thresholds):
    result = []
    for row in rows:
        instant = row['instante']
        record = {'distrito': row['cod_distrito'], 'instante': instant, 'hora': row['hora'],
                  'accidentes': observed.get(row_key(row), observed.get(instant)),
                  'imputadas': row.get('imputadas', [])}
        for name, probabilities in predictions.items():
            record[name] = probabilities.get(row_key(row), probabilities.get(instant))
            decision = int(record[name] > thresholds[name])
            record['decision_' + name] = decision
            record['acierto_' + name] = None if record['accidentes'] is None else decision == int(record['accidentes'] > 0)
        result.append(record)
    return result


# ==============================================================================
# PASO 5B: Leer observaciones de varios distritos en una única consulta
# QUÉ: Mantener la clave distrito-instante en el contraste posterior.
# POR QUÉ: No mezclar accidentes de distritos distintos que comparten hora.
# ==============================================================================
def observed_districts(districts, date, source=MAP_DATA):
    if len(districts) == 1:
        return observed_day(districts[0], date, source)
    if not source.exists():
        return {}
    catalog = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    codes = {catalog[str(code)]: code for code in districts}
    placeholders = ','.join('?' for _ in codes)
    sql = 'SELECT distrito, instante, accidentes FROM horas WHERE fecha = ? AND distrito IN (' + placeholders + ')'
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as connection:
        frame = pd.read_sql_query(sql, connection, params=[date, *codes])
    result = {}
    for row in frame.itertuples():
        key = codes[row.distrito], int(pd.Timestamp(row.instante).timestamp())
        if key in result:
            raise ValueError('Hay claves distrito-hora duplicadas en las observaciones.')
        result[key] = int(row.accidentes)
    return result


def predict_whole_day(district, date, with_weather=False):
    districts = district_selection(district)
    rows = []
    for code in districts:
        rows.extend(day_scenarios(code, date))
    with PREDICTION_LOCK:
        spark, models = prediction_resources()
        if with_weather:
            add_weather(rows, historical_weather(spark, districts, rows))
        predictions = score_day(spark, models, rows, with_weather)
    observed = observed_districts(districts, date)
    records = day_comparison(rows, predictions, observed, saved_thresholds())
    records.sort(key=lambda row: (row['instante'], row['distrito']))
    return {'distrito': districts[0], 'distritos': districts, 'fecha': date, 'scope': 'dia',
            'meteorologia_historica': with_weather, 'rows': records}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distrito', type=int, nargs='+', required=True)
    parser.add_argument('--fecha', required=True)
    parser.add_argument('--meteorologia-historica', action='store_true')
    args = parser.parse_args()
    print(json.dumps(predict_whole_day(args.distrito, args.fecha, args.meteorologia_historica), ensure_ascii=False))
