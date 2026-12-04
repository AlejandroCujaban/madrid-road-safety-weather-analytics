"""Inferencia de una casilla con las regresiones Spark ML guardadas, sin entrenar."""
import argparse
from datetime import datetime
from functools import lru_cache
import json
import math
from threading import Lock

import pandas as pd
from project_paths import AYUNTAMIENTO, ROOT
from weather_features import BOUNDS as LIMITS

BASE = AYUNTAMIENTO / '03.1-ayuntamiento_lr_calendario'
METEO = AYUNTAMIENTO / '04.1-modelo_meteorologico'
PREDICTION_LOCK = Lock()


# ==============================================================================
# PASO 1: Validar el escenario y reproducir el calendario del panel
# QUÉ: Preparar únicamente las entradas de los modelos guardados.
# POR QUÉ: El día semanal es lunes=1; las horas ambiguas no se resuelven en silencio.
# ==============================================================================
def scenario_row(district, date, hour, weather):
    catalog = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    if str(district) not in catalog:
        raise ValueError('Selecciona un distrito válido.')
    if hour is None or int(hour) != hour or not 0 <= hour <= 23:
        raise ValueError('La hora debe ser un entero entre 0 y 23.')
    try:
        local = pd.Timestamp(datetime.fromisoformat(str(date)[:10]).replace(hour=int(hour)))
        local.tz_localize('Europe/Madrid', ambiguous='raise', nonexistent='raise')
    except Exception as error:
        raise ValueError('Fecha u hora no válida: las horas inexistentes o repetidas por cambio de hora no se admiten en esta vista.') from error
    row = {'cod_distrito': int(district), 'hora_del_dia': int(hour),
           'dia_semana': local.isoweekday(), 'mes': local.month}
    for name, (low, high) in LIMITS.items():
        value = weather.get(name)
        if value is not None and (not math.isfinite(float(value)) or not low <= float(value) <= high):
            raise ValueError(f'{name}: introduce un valor entre {low} y {high}, o deja vacío.')
        row[name] = None if value is None else float(value)
    return row


# ==============================================================================
# PASO 2: Reutilizar una única sesión y los pipelines ya entrenados
# QUÉ: Cargar ambos modelos al realizar la primera consulta de predicción.
# POR QUÉ: Cambiar de pestaña no inicia Spark ni cada consulta vuelve a cargar modelos.
# ==============================================================================
@lru_cache(maxsize=1)
def prediction_resources():
    from pyspark.ml import PipelineModel
    from pyspark.sql import SparkSession
    for folder in [BASE, METEO]:
        if not (folder / 'modelo').is_dir():
            raise FileNotFoundError(f'Falta el modelo guardado: {folder / "modelo"}')
    spark = (SparkSession.builder.master('local[2]').appName('DashboardInferencia')
             .config('spark.sql.session.timeZone', 'Europe/Madrid')
             .config('spark.sql.shuffle.partitions', '2').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    models = [PipelineModel.load(str(folder / 'modelo')) for folder in [BASE, METEO]]
    print('Inferencia: modelos de calendario y meteorología cargados; sin entrenamiento.')
    return spark, models


# ==============================================================================
# PASO 3: Puntuar una sola fila conservando imputación y codificación entrenadas
# QUÉ: Ejecutar transform en los dos pipelines y devolver probabilidades.
# POR QUÉ: No recrear transformaciones ni usar información posterior al accidente.
# ==============================================================================
def predict_scenario(district, date, hour, weather):
    from pyspark.ml.functions import vector_to_array
    row = scenario_row(district, date, hour, weather)
    with PREDICTION_LOCK:
        spark, models = prediction_resources()
        schema = 'cod_distrito int, hora_del_dia int, dia_semana int, mes int, '
        schema += ', '.join(name + ' double' for name in LIMITS)
        frame = spark.createDataFrame([row], schema=schema)
        frame.printSchema()
        frame.show(1, truncate=False)
        probabilities = []
        for model in models:
            scored = model.transform(frame).select(vector_to_array('probability')[1].alias('p'))
            value = float(scored.first().p)
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError('El modelo devolvió una probabilidad inválida.')
            probabilities.append(value)
        print('Probabilidades calendario / meteorología:', probabilities)
    return {'calendario': probabilities[0], 'meteorologia': probabilities[1],
            'diferencia_pp': 100 * (probabilities[1] - probabilities[0]),
            'imputadas': [name for name in LIMITS if row[name] is None]}


# ==============================================================================
# PASO 3B: Leer el resultado histórico sin usarlo como entrada del modelo
# QUÉ: Consultar exclusivamente el distrito y hora solicitados en el agregado.
# POR QUÉ: Sin filas disponibles no se puede afirmar que hubo cero accidentes.
# ==============================================================================
def observed_hour(district, date, hour, source=None):
    import sqlite3
    from dashboard_geography import MAP_DATA, query_counts
    catalog = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    source = source or MAP_DATA
    if not source.exists():
        return None
    try:
        counts = query_counts(source, date, date, [catalog[str(district)]],
                              [datetime.fromisoformat(date).weekday()], [int(hour)])
    except (sqlite3.Error, pd.errors.DatabaseError):
        return None
    if counts.empty:
        return None
    total = int(counts.accidentes.sum())
    return {'accidentes': total, 'label': int(total > 0)}


# ==============================================================================
# PASO 3C: Aplicar los umbrales ya fijados antes de evaluar 2026
# QUÉ: Recuperar el umbral publicado de cada modelo y comprobar su decisión.
# POR QUÉ: Un porcentaje no acierta o falla por sí solo; no se ajusta al resultado.
# ==============================================================================
@lru_cache(maxsize=1)
def saved_thresholds():
    return {name: float(json.loads((folder / 'metricas.json').read_text())['umbral'])
            for name, folder in [('calendario', BASE), ('meteorologia', METEO)]}


def compare_outcome(result, observed):
    if observed is None:
        return []
    thresholds = saved_thresholds()
    rows = []
    for name in ['calendario', 'meteorologia']:
        decision = int(result[name] > thresholds[name])
        rows.append({'modelo': name, 'umbral': thresholds[name], 'decision': decision,
                     'acierto': decision == observed['label']})
    return rows


# ==============================================================================
# PASO 4: Ofrecer una consulta reproducible desde la raíz
# QUÉ: Usar el mismo recorrido que el botón de Dash.
# POR QUÉ: Poder comprobar la inferencia sin abrir el navegador.
# ==============================================================================
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distrito', type=int, required=True)
    parser.add_argument('--fecha', required=True)
    parser.add_argument('--hora', type=int, required=True)
    for name in LIMITS:
        parser.add_argument('--' + name, type=float)
    args = vars(parser.parse_args())
    district, date, hour = args.pop('distrito'), args.pop('fecha'), args.pop('hora')
    print(json.dumps(predict_scenario(district, date, hour, args), ensure_ascii=False))
