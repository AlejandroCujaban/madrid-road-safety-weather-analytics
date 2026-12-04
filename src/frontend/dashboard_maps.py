"""Vistas geográficas históricas de Dash, con cartografía local."""
import json
import hashlib
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from dash import Input, Output, State, ctx, dcc, html
from aemet_geography import validate_districts
from dashboard_geography import MAP_DATA, query_counts, replay_day, advance_replay

MAP_CONFIG = {'displaylogo': False, 'displayModeBar': False,
              'scrollZoom': False, 'doubleClick': False}

GEOMETRY = Path(__file__).resolve().parents[2] / 'data/aemet/01-estaciones/distritos_wgs84.geojson'


def load_geometry(path=GEOMETRY):
    geometry = json.loads(path.read_text())
    validate_districts(geometry)
    catalog = json.loads((GEOMETRY.parents[3] / 'config/districts.json').read_text())
    # El código oficial enlaza nombres con diferencias de espacios y guiones.
    for feature in geometry['features']:
        code = str(int(feature['properties']['COD_DIS']))
        feature['properties']['COD_DIS'] = code
        feature['properties']['NOMBRE'] = catalog['distritos'][code]
    return geometry

# ==============================================================================
# PASO 1: Presentar filtros propios del mapa y fecha para la reproducción
# QUÉ: El mapa de concentración comparte periodo y distritos con la vista inicial.
# POR QUÉ: La reproducción usa un día completo independiente, sin ambigüedad.
# ==============================================================================
def concentration_layout():
    return html.Section([
        html.H2('Distribución geográfica'),
        html.P('Recuentos registrados, no tasas de riesgo. Periodo y distritos: filtros superiores. '
               'Los distritos fuera de selección quedan sin colorear.'),
        html.Label('Días de la semana', htmlFor='map-days'),
        dcc.Checklist(id='map-days', options=[{'label': name, 'value': i} for i, name in
            enumerate(['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'])], value=list(range(7)), inline=True),
        html.Label('Horas locales incluidas', htmlFor='map-hours'),
        dcc.RangeSlider(id='map-hours', min=0, max=23, step=1, value=[0, 23],
                        marks={i: f'{i:02d}:00' for i in [0, 6, 12, 18, 23]}),
        dcc.Loading([html.P(id='map-selection', role='status'),
            html.Div(dcc.Graph(responsive=True, id='concentration', config=MAP_CONFIG), id='concentration-view')], type='circle'),
    ], className='chart map-section')


# ==============================================================================
# PASO 1B: Mantener la reproducción en una sección independiente
# QUÉ: Mostrar controles y estado fuera del lienzo del mapa.
# POR QUÉ: El usuario debe poder comprobar el avance sin depender del color.
# ==============================================================================
def replay_layout(daily):
    return html.Section([
        html.H2('Acumulación diaria'),
        html.P(id='prediction-replay-context', role='status'),
        html.P('Reproducción histórica del día completo y los 21 distritos. '
               'La hora mostrada queda incluida en el acumulado; escala fija para todo el día.'),
        html.Label('Día que reproducir', htmlFor='map-date'),
        dcc.DatePickerSingle(id='map-date', min_date_allowed=daily.fecha.min(),
            max_date_allowed=daily.fecha.max(), date=daily.fecha.max(), display_format='DD/MM/YYYY'),
        html.Div([html.Button('Reproducir', id='day-play', n_clicks=0),
            html.Button('Pausa', id='day-pause', n_clicks=0),
            html.Button('Reiniciar', id='day-reset', n_clicks=0)], className='replay-controls'),
        html.P(id='day-status', role='status'),
        dcc.Slider(id='day-step', min=0, max=24, step=1, value=0, marks={0: 'Inicio'},
                   tooltip={'placement': 'bottom'}),
        dcc.Store(id='day-data'),
        dcc.Interval(id='day-clock', interval=1200, disabled=True),
        dcc.Loading(html.Div(dcc.Graph(responsive=True, id='daily-map', config=MAP_CONFIG), id='daily-map-view'), type='circle'),
        html.P('Fuente: panel horario municipal y polígonos oficiales locales. '
               'Esta reproducción histórica aún no consume las salidas de Structured Streaming.'),
    ], className='chart map-section')

# ==============================================================================
# PASO 1C: Identificar los datos que debe volver a pintar el mapa
# QUÉ: Cambiar la identidad de la capa cuando cambian valores o selección.
# POR QUÉ: Reutilizar la capa anterior puede conservar el relleno en MapLibre.
# ==============================================================================
def map_bounds(geometry):
    points = []
    for feature in geometry['features']:
        shape = feature['geometry']
        polygons = shape['coordinates']
        if shape['type'] == 'Polygon':
            polygons = [polygons]
        for polygon in polygons:
            for ring in polygon:
                points.extend(ring)
    longitude, latitude = zip(*points)
    return [[min(longitude), min(latitude)], [max(longitude), max(latitude)]]


def map_revision(values):
    return hashlib.sha1(repr(values).encode('utf-8')).hexdigest()


# ==============================================================================
# PASO 1D: Calcular el relleno de cada distrito con los recuentos actuales
# QUÉ: Dar a cada polígono un color explícito entre blanco y el máximo de la escala.
# POR QUÉ: La reproducción no debe depender del relleno almacenado de otra hora.
# ==============================================================================
def district_layers(geometry, values, scale, maximum):
    layers = []
    for feature, value in zip(geometry['features'], values):
        color = '#FFFFFF'
        if pd.notna(value) and value > 0:
            color = sample_colorscale(scale, [min(1, float(value) / maximum)])[0]
        source = {'type': 'FeatureCollection', 'features': [feature]}
        layers.append({'source': source, 'sourcetype': 'geojson', 'type': 'fill',
                       'color': color, 'below': 'traces'})
    layers.append({'source': geometry, 'sourcetype': 'geojson', 'type': 'line',
                   'color': '#8894b0', 'line': {'width': .8}, 'below': 'traces'})
    return layers


# ==============================================================================
# PASO 2: Dibujar los polígonos sin teselas ni servicios externos
# QUÉ: Relacionar distritos por su código oficial y conservar el tema visual.
# POR QUÉ: La cartografía no debe depender de coincidencias aproximadas de nombres.
# ==============================================================================
def district_map(geometry, counts, theme, cumulative=False, maximum=None):
    names = [f['properties']['NOMBRE'] for f in geometry['features']]
    codes = [str(f['properties']['COD_DIS']) for f in geometry['features']]
    values = counts.set_index('distrito').accidentes.reindex(names).astype(float)
    dark = theme == 'dark'
    surface = '#171B30' if dark else '#FFFFFF'
    scale = ['#FFFFFF', '#fd8d3c', '#d7301f', '#7f0000'] if cumulative else ['#FFFFFF', '#1E67C2', '#202E92', '#23157B', '#2F0360', '#37003A']
    maximum = maximum or (max(1, values.max()) if values.notna().any() else 1)
    revision = map_revision((values.tolist(), scale, maximum, theme))
    figure = go.Figure(go.Choroplethmap(uid=revision, geojson=geometry, locations=codes,
        featureidkey='properties.COD_DIS', z=values.tolist(), text=names,
        colorscale=scale, zmin=0, zmax=maximum,
        showscale=bool(values.fillna(0).gt(0).any()),
        marker_opacity=0, marker_line_width=0,
        colorbar={'title': 'Accidentes'},
        hovertemplate='%{text}<br>%{z:,.0f} accidentes<extra></extra>'))
    background = {'version': 8, 'sources': {}, 'layers': [
        {'id': 'background', 'type': 'background', 'paint': {'background-color': surface}}]}
    figure.update_layout(map={'style': background,
        'layers': district_layers(geometry, values, scale, maximum), 'center': {'lat': 40.47, 'lon': -3.69}, 'zoom': 9},
        paper_bgcolor=surface, font={'color': '#eef0fa' if dark else '#37003A'},
        margin={'l': 0, 'r': 100, 't': 15, 'b': 0, 'autoexpand': False}, height=560, datarevision=revision, dragmode=False,
        meta={'map_bounds': map_bounds(geometry)}, map_uirevision='district-camera')
    if counts.empty:
        figure.add_annotation(text='Sin datos para esta selección', x=.5, y=.5,
                              xref='paper', yref='paper', showarrow=False)
    return figure

# ==============================================================================
# PASO 3: Dibujar una hora concreta con el acumulado correspondiente
# QUÉ: Actualizar el mapa y mostrar el instante y el total como texto visible.
# POR QUÉ: El avance no depende solo de apreciar diferencias de intensidad de color.
# ==============================================================================
def daily_snapshot(geometry, data, step, theme, paused=True):
    if not data or not data.get('labels'):
        empty = pd.DataFrame(columns=['distrito', 'accidentes'])
        message = (data or {}).get('error', 'Selecciona un día disponible.')
        return district_map(geometry, empty, theme, True), message
    step = max(0, min(int(step or 0), len(data['labels'])))
    counts = pd.DataFrame(data['counts'], columns=data['districts'])
    totals = counts.iloc[:step].sum()
    current = counts.iloc[step - 1] if step else totals * 0
    values = totals.rename_axis('distrito').reset_index(name='accidentes')
    figure = district_map(geometry, values, theme, True, data['maximum'])
    names = [f['properties']['NOMBRE'] for f in geometry['features']]
    figure.data[0].customdata = [[int(current[name]), int(totals[name])] for name in names]
    figure.data[0].hovertemplate = '%{text}<br>Hora: %{customdata[0]}<br>Acumulado: %{customdata[1]}<extra></extra>'
    label = data['labels'][step - 1] if step else 'Inicio del día'
    state = 'Finalizado' if step == len(counts) else ('En pausa' if paused else 'Reproduciendo')
    status = (f"{state} · {data['date']} · {label} · paso {step}/{len(counts)} · "
              f"{int(current.sum())} accidentes en la hora · {int(totals.sum())} acumulados")
    return figure, status


# ==============================================================================
# PASO 3B: Sustituir el lienzo cuando cambian los datos del mapa
# QUÉ: Renovar el lienzo cuando cambian los datos, también en reproducción.
# POR QUÉ: La clave fija impedía aplicar el relleno nuevo de las horas acumuladas.
# ==============================================================================
def refreshed_map(figure, graph_id):
    key = figure.layout.datarevision
    return html.Div(dcc.Graph(id=graph_id, figure=figure, responsive=True,
                             config=MAP_CONFIG), key=key)


# ==============================================================================
# PASO 4: Registrar las consultas de los dos mapas
# QUÉ: Leer cartografía una vez y consultar solo recuentos de la selección.
# POR QUÉ: La reproducción es histórica; la conexión al streaming será otra etapa.
# ==============================================================================
def register_maps(app, source=MAP_DATA, geometry_path=GEOMETRY):
    geometry = load_geometry(geometry_path)
    @app.callback(Output('concentration-view', 'children'), Output('map-selection', 'children'),
        Input('dates', 'start_date'),
        Input('dates', 'end_date'), Input('districts', 'value'), Input('map-days', 'value'),
        Input('map-hours', 'value'), Input('theme', 'value'))
    def concentration(start, end, districts, days, hours, theme):
        counts = query_counts(source, start, end, districts, days, list(range(hours[0], hours[1] + 1)))
        status = ('Sin datos para esta selección' if counts.empty else
            f'{int(counts.accidentes.sum()):,} accidentes · {len(counts)} distritos · '
            f'{start} a {end} · {hours[0]:02d}:00–{hours[1]:02d}:00 · '
            f'{len(days)} días de semana incluidos. Escala de color ajustada a esta selección.')
        return refreshed_map(district_map(geometry, counts, theme), 'concentration'), status
    register_replay(app, source, geometry)


# ==============================================================================
# PASO 5: Cargar un día una vez y controlar su reproducción
# QUÉ: Separar la consulta de datos, el reloj y la presentación del mapa.
# POR QUÉ: Cada avance reutiliza solo los 21 distritos y las 23–25 horas del día.
# ==============================================================================
def register_replay(app, source, geometry):
    names = [f['properties']['NOMBRE'] for f in geometry['features']]
    app.callback(Output('day-data', 'data'), Input('map-date', 'date'))(
        lambda date: replay_day(source, date, names))
    @app.callback(Output('day-step', 'value'), Output('day-clock', 'disabled'),
        Output('day-step', 'max'), Output('day-step', 'marks'),
        Input('day-data', 'data'), Input('day-play', 'n_clicks'),
        Input('day-pause', 'n_clicks'), Input('day-reset', 'n_clicks'),
        Input('day-clock', 'n_intervals'), State('day-step', 'value'), State('day-clock', 'disabled'))
    def control(data, play, pause, reset, ticks, step, paused):
        labels = (data or {}).get('labels', [])
        value, disabled = advance_replay(ctx.triggered_id, step, len(labels), paused)
        marks = {0: 'Inicio'}
        for i, label in enumerate(labels, 1):
            if i % 4 == 0 or i == len(labels) or label.startswith('02:'):
                marks[i] = label
        return value, disabled, max(1, len(labels)), marks
    @app.callback(Output('daily-map-view', 'children'), Output('day-status', 'children'),
        Input('day-data', 'data'), Input('day-step', 'value'),
        Input('theme', 'value'), Input('day-clock', 'disabled'))
    def snapshot(data, step, theme, paused):
        figure, status = daily_snapshot(geometry, data, step, theme, paused)
        return refreshed_map(figure, 'daily-map'), status
