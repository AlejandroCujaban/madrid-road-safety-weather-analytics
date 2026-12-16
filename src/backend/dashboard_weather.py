"""Prepara agregados meteorológicos del dashboard sin cambiar el pipeline Spark."""
import json
import argparse
import numpy as np
import pandas as pd
from project_paths import ROOT, PROCESSED
from eda_ayuntamiento import PANEL, read_blocks, measurements
from dashboard_data import daily_block
from weather_features import BOUNDS

OUTPUT = PROCESSED / 'dashboard'
VARIABLES = {81: 'velocidad_viento', 82: 'direccion_viento', 83: 'temperatura',
             86: 'humedad_relativa', 87: 'presion_barometrica', 88: 'radiacion_solar', 89: 'precipitacion'}
STATES = ['validas', 'ausentes', 'no_finitas', 'no_numericas', 'anomalas', 'rechazadas']
RAIN_STATES = ['Más de 0 mm', '0 mm', 'Sin medición', 'Valor inválido']

# ==============================================================================
# PASO 1: Clasificar valores publicados sin confundir ausencia con cero
# QUÉ: Dar un único estado a cada casilla H01–H24 según valor, límites y bandera.
# POR QUÉ: Los porcentajes deben sumar 100 sin contar incidencias dos veces.
# ==============================================================================
def quality_block(block):
    hours = [f'H{i:02}' for i in range(1, 25)]
    flags = [f'V{i:02}' for i in range(1, 25)]
    raw = pd.Series(block[hours].to_numpy().ravel()).astype('string').fillna('').str.strip()
    numeric = pd.to_numeric(raw.str.replace(',', '.', regex=False), errors='coerce')
    validation = pd.Series(block[flags].to_numpy().ravel()).astype('string').str.strip().str.upper()
    variable = block.MAGNITUD.astype(int).map(VARIABLES)
    low = np.repeat(variable.map(lambda v: BOUNDS.get(v, (-np.inf, np.inf))[0]).to_numpy(), 24)
    high = np.repeat(variable.map(lambda v: BOUNDS.get(v, (-np.inf, np.inf))[1]).to_numpy(), 24)
    nonfinite = numeric.isin([np.inf, -np.inf]) | raw.str.lower().isin(['nan', 'inf', '-inf', 'infinity', '-infinity'])
    conditions = [raw.eq(''), nonfinite, numeric.isna(), numeric.lt(low) | numeric.gt(high), validation.ne('V')]
    status = np.select([c.to_numpy(dtype=bool, na_value=False) for c in conditions],
                       ['ausentes', 'no_finitas', 'no_numericas', 'anomalas', 'rechazadas'], default='validas')
    result = pd.DataFrame({'fecha': pd.to_datetime(block[['ANO', 'MES', 'DIA']].rename(
        columns={'ANO': 'year', 'MES': 'month', 'DIA': 'day'})).dt.strftime('%Y-%m-%d'),
        'estacion': block.ESTACION.astype(int), 'variable': variable})
    for state in STATES:
        result[state] = (status.reshape(-1, 24) == state).sum(axis=1)
    result['total'] = 24
    return result.groupby(['fecha', 'estacion', 'variable'], as_index=False)[[*STATES, 'total']].sum()

# ==============================================================================
# PASO 2: Resumir la calidad por fecha de origen, estación y magnitud
# QUÉ: Leer los CSV locales por bloques y guardar exclusivamente recuentos.
# POR QUÉ: El dashboard no necesita las observaciones individuales ni iniciar Spark.
# ==============================================================================
def prepare_quality(paths, output=OUTPUT):
    parts, ignored = [], 0
    for path in sorted(paths):
        for block in pd.read_csv(path, sep=';', dtype=str, keep_default_na=False, chunksize=20000):
            supported = pd.to_numeric(block.MAGNITUD).isin(VARIABLES)
            ignored += int((~supported).sum())
            block = block.loc[supported].reset_index(drop=True)
            if not block.empty:
                parts.append(quality_block(block))
    if not parts:
        raise ValueError('No hay mediciones meteorológicas locales.')
    quality = pd.concat(parts).groupby(['fecha', 'estacion', 'variable'], as_index=False)[[*STATES, 'total']].sum()
    if not quality[STATES].sum(axis=1).eq(quality.total).all():
        raise ValueError('Los estados de calidad no concilian.')
    output.mkdir(parents=True, exist_ok=True)
    quality.to_csv(output / 'calidad_estaciones.csv', index=False)
    print(quality.head(5).to_string(index=False))
    print('Casillas publicadas por estado:', quality[[*STATES, 'total']].sum().to_dict())
    print('Filas de magnitudes fuera del alcance:', ignored)
    return quality

# ==============================================================================
# PASO 3: Comparar lluvia con accidentes usando todas las franjas del panel
# QUÉ: Agregar accidentes y casillas por día, distrito y estado de precipitación.
# POR QUÉ: Usar solo accidentes eliminaría los denominadores y sesgaría la proporción.
# ==============================================================================
def rain_block(block, seen):
    daily_block(block, seen)
    rain = measurements(block).precipitacion
    status = pd.Series('Sin medición', index=block.index)
    status.loc[rain.eq(0)] = '0 mm'
    status.loc[rain.gt(0)] = 'Más de 0 mm'
    low, high = BOUNDS['precipitacion']
    status.loc[rain.lt(low) | rain.gt(high)] = 'Valor inválido'
    dates = pd.to_datetime(block.fecha_hora, utc=True).dt.tz_convert('Europe/Madrid')
    facts = pd.DataFrame({'fecha': dates.dt.strftime('%Y-%m-%d'), 'distrito': block.distrito,
        'estado': status, 'franjas': 1, 'accidentes': block.num_accidentes, 'positivas': block.label})
    return facts.groupby(['fecha', 'distrito', 'estado'], as_index=False)[['franjas', 'accidentes', 'positivas']].sum()


def prepare_rain(source=PANEL, output=OUTPUT):
    fields = ['fecha_hora', 'distrito', 'anio', 'mes', 'dia_semana', 'hora_del_dia', 'num_accidentes', 'label']
    _, blocks = read_blocks(source, fields)
    parts, seen = [], set()
    for block in blocks:
        parts.append(rain_block(block, seen))
    result = pd.concat(parts).groupby(['fecha', 'distrito', 'estado'], as_index=False)[['franjas', 'accidentes', 'positivas']].sum()
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / 'lluvia_diaria.csv', index=False)
    print('Comparación de lluvia:', result.groupby('estado')[['franjas', 'accidentes', 'positivas']].sum())
    return result

# ==============================================================================
# PASO 4: Incorporar ubicación y distrito del catálogo existente
# QUÉ: Enlazar por código y seleccionar las 21 estaciones iniciales del dashboard.
# POR QUÉ: La selección de la interfaz no debe recortar fuentes ni entrenamiento.
# ==============================================================================
def station_catalog(stations=None):
    if stations is None:
        stations = pd.read_csv(ROOT / 'data/estaciones/estaciones-metereologicas.csv', sep=';')
    config = json.loads((ROOT / 'config/districts.json').read_text())
    stations = stations.rename(columns={'CÓDIGO_CORTO': 'estacion', 'ESTACION': 'nombre',
                                       'LONGITUD': 'longitude', 'LATITUD': 'latitude'})
    stations['distrito'] = stations.estacion.astype(str).map(
        {key: config['distritos'][str(value)] for key, value in config['estaciones'].items()})
    if stations.estacion.duplicated().any():
        raise ValueError('El catálogo contiene estaciones duplicadas.')
    selected = json.loads((ROOT / 'config/dashboard_stations.json').read_text())['estaciones']
    if len(selected) != 21 or len(set(selected)) != 21:
        raise ValueError('El dashboard debe configurar 21 códigos de estación distintos.')
    if not set(selected).issubset(set(stations.estacion)):
        raise ValueError('La selección del dashboard contiene estaciones desconocidas.')
    stations = stations.set_index('estacion').loc[selected].reset_index()
    return stations[['estacion', 'nombre', 'distrito', 'longitude', 'latitude']]


def rain_summary(data, start, end, districts):
    if not start or not end or start > end or not districts:
        selected = data.iloc[:0]
    else:
        selected = data.loc[data.fecha.between(start[:10], end[:10]) & data.distrito.isin(districts)]
    summary = selected.groupby('estado')[['franjas', 'accidentes', 'positivas']].sum()
    summary = summary.reindex(RAIN_STATES, fill_value=0).reset_index()
    summary['proporcion'] = 100 * summary.positivas / summary.franjas.replace(0, np.nan)
    return summary


# ==============================================================================
# PASO 5: Consultar los agregados de calidad con los filtros de la interfaz
# QUÉ: Enlazar estaciones por código y conservar el denominador publicado.
# POR QUÉ: Una estación sin filas no tiene porcentaje y debe permanecer sin evaluar.
# ==============================================================================
def quality_data(quality, catalog, start, end, districts):
    stations = catalog.loc[catalog.distrito.isin(districts or [])]
    if not start or not end or start > end:
        selected = quality.iloc[:0]
    else:
        selected = quality.loc[quality.fecha.between(start[:10], end[:10]) & quality.estacion.isin(stations.estacion)]
    grouped = selected.groupby(['estacion', 'variable'], as_index=False)[[*STATES, 'total']].sum()
    grouped['validas_pct'] = 100 * grouped.validas / grouped.total
    return grouped, stations


# ==============================================================================
# PASO 6: Resumir incidencias por periodo sin promediar porcentajes de estaciones
# QUÉ: Sumar estados publicados y dividir entre el total del mismo periodo.
# POR QUÉ: Las estaciones con distinta cobertura necesitan pesos por publicación.
# ==============================================================================
def quality_timeline(quality, catalog, start, end, districts, variable, frequency):
    periods = {'semanal': 'W-SUN', 'mensual': 'M', 'anual': 'Y'}
    if frequency not in periods:
        raise ValueError('Agregación desconocida.')
    stations = catalog.loc[catalog.distrito.isin(districts or [])]
    selected = quality.iloc[:0].copy()
    if start and end and start <= end:
        mask = quality.fecha.between(start[:10], end[:10])
        mask &= quality.estacion.isin(stations.estacion) & quality.variable.eq(variable)
        selected = quality.loc[mask].copy()
    selected['periodo'] = pd.to_datetime(selected.fecha).dt.to_period(periods[frequency]).dt.start_time
    series = selected.groupby('periodo')[[*STATES, 'total']].sum()
    if not series.empty:
        # Un periodo intermedio sin publicaciones corta la línea; no es 0 %.
        dates = pd.period_range(series.index.min(), series.index.max(), freq=periods[frequency])
        series = series.reindex(dates.start_time.rename('periodo'))
    for state in STATES:
        series[state + '_pct'] = 100 * series[state] / series.total.where(series.total.gt(0))
    return series.reset_index()



if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    prepare_quality((ROOT / 'data/meteorologia').glob('*.csv'))
    prepare_rain()
