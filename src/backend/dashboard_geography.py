"""Preparación y consultas locales de recuentos horarios para los mapas."""
import sqlite3
import pandas as pd
from dashboard_data import daily_block
from eda_ayuntamiento import PANEL, read_blocks
from project_paths import PROCESSED

MAP_DATA = PROCESSED / 'dashboard/mapas.sqlite'

# ==============================================================================
# PASO 1: Preparar una tabla local de recuentos sin datos personales
# QUÉ: Validar el panel por bloques y guardar hora absoluta, fecha y distrito.
# POR QUÉ: SQLite permite consultar periodos sin cargar el panel en cada callback.
# ==============================================================================
def prepare_maps(source=PANEL, output=MAP_DATA):
    fields = ['fecha_hora', 'distrito', 'anio', 'mes', 'dia_semana',
              'hora_del_dia', 'num_accidentes', 'label']
    _, blocks = read_blocks(source, fields)
    output.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with sqlite3.connect(output) as connection:
        connection.execute('DROP TABLE IF EXISTS horas')
        for block in blocks:
            daily_block(block, seen)
            utc = pd.to_datetime(block.fecha_hora, utc=True)
            local = utc.dt.tz_convert('Europe/Madrid')
            values = pd.DataFrame({'instante': utc.dt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'fecha': local.dt.strftime('%Y-%m-%d'), 'distrito': block.distrito,
                'dia': local.dt.dayofweek, 'hora': local.dt.hour,
                'accidentes': block.num_accidentes})
            values.to_sql('horas', connection, if_exists='append', index=False)
        connection.execute('CREATE UNIQUE INDEX clave_horaria ON horas(fecha, distrito, instante)')
        print(pd.read_sql_query('SELECT COUNT(*) AS franjas, SUM(accidentes) AS accidentes FROM horas', connection))
    print(f'Mapas preparados: {output}')

# ==============================================================================
# PASO 2: Consultar exclusivamente el periodo seleccionado
# QUÉ: Filtrar con parámetros SQL y devolver recuentos pequeños.
# POR QUÉ: Nunca interpolamos valores del usuario dentro del código SQL.
# ==============================================================================
def query_counts(source, start, end, districts, weekdays, hours, daily=False):
    columns = ['instante', 'distrito', 'accidentes'] if daily else ['distrito', 'accidentes']
    if not start or not end or start > end or not districts or not weekdays or not hours:
        return pd.DataFrame(columns=columns)
    if source is None:
        from dashboard_database import district_counts

        return district_counts(start, end, districts, weekdays, hours, daily)
    placeholders = lambda values: ','.join('?' for _ in values)
    filters = ('fecha BETWEEN ? AND ? AND distrito IN (' + placeholders(districts)
               + ') AND dia IN (' + placeholders(weekdays) + ') AND hora IN ('
               + placeholders(hours) + ')')
    group = 'instante, distrito' if daily else 'distrito'
    sql = f'SELECT {group}, SUM(accidentes) AS accidentes FROM horas WHERE {filters} GROUP BY {group} ORDER BY {group}'
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as connection:
        return pd.read_sql_query(sql, connection, params=[start, end, *districts, *weekdays, *hours])

# ==============================================================================
# PASO 3: Validar las casillas de un día antes de reproducirlo
# QUÉ: Exigir todas sus horas físicas y todos los distritos, sin imputar ausencias.
# POR QUÉ: Un día de cambio de hora debe tener exactamente 23 o 25 pasos.
# ==============================================================================
def prepare_replay(counts, names):
    if counts.empty:
        return {'labels': [], 'error': 'No hay datos para el día seleccionado.'}
    hourly = counts.pivot(index='instante', columns='distrito', values='accidentes').sort_index()
    instants = pd.to_datetime(hourly.index, utc=True)
    local = instants.tz_convert('Europe/Madrid')
    start = local[0].normalize()
    expected = pd.date_range(start, start + pd.DateOffset(days=1), freq='h', inclusive='left')
    if (set(hourly.columns) != set(names) or hourly.isna().any().any()
            or list(instants) != list(expected.tz_convert('UTC'))):
        raise ValueError('El día contiene casillas ausentes; no se imputan como cero.')
    hourly = hourly.reindex(columns=names)
    if (hourly < 0).any().any() or (hourly % 1 != 0).any().any():
        raise ValueError('El día contiene recuentos inválidos.')
    return {'date': start.strftime('%Y-%m-%d'), 'districts': names,
            'labels': local.strftime('%H:%M %z').tolist(),
            'counts': hourly.astype(int).values.tolist(),
            'maximum': max(1, int(hourly.cumsum().max().max()))}


# ==============================================================================
# PASO 3B: Cargar un día o explicar por qué no puede reproducirse
# QUÉ: Consultar únicamente sus recuentos y preparar un resultado pequeño.
# POR QUÉ: Datos ausentes o incompletos deben detener la reproducción visiblemente.
# ==============================================================================
def replay_day(source, date, names):
    try:
        counts = query_counts(source, date, date, names, list(range(7)), list(range(24)), daily=True)
        return prepare_replay(counts, names)
    except (sqlite3.Error, pd.errors.DatabaseError):
        return {'labels': [], 'error': 'No se pueden leer los datos. Ejecuta src/backend/dashboard_geography.py.'}
    except ValueError as error:
        return {'labels': [], 'error': str(error)}


# ==============================================================================
# PASO 4: Resolver cada acción de reproducción
# QUÉ: Iniciar, pausar, reiniciar y detener el reloj al completar las horas del día.
# POR QUÉ: Cambiar de fecha debe empezar desde cero y sin reproducción pendiente.
# ==============================================================================
def advance_replay(event, step, total, paused):
    step = max(0, min(int(step or 0), total))
    if not total or event in (None, 'day-data', 'day-reset'):
        return 0, True
    if event == 'day-pause':
        return step, True
    if event == 'day-play':
        return (0 if step == total else step), False
    if event == 'day-clock' and not paused:
        step = min(total, step + 1)
    return step, bool(paused or step == total)


if __name__ == '__main__':
    prepare_maps()
