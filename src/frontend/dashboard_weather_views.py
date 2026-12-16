"""Calidad de estaciones y asociación descriptiva entre lluvia y accidentes."""
import pandas as pd
import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html
from dashboard_weather import OUTPUT, STATES, station_catalog, rain_summary, quality_data, quality_timeline
from eda_ayuntamiento import WEATHER
from dashboard_maps import load_geometry, map_revision, map_bounds, MAP_CONFIG, refreshed_map

DISTRICTS = load_geometry()

# ==============================================================================
# PASO 1: Explicar fuentes y denominadores antes de mostrar los gráficos
# QUÉ: Separar la calidad de la fuente meteorológica de la comparación del panel.
# POR QUÉ: Un valor publicado por una estación no es una franja distrito-hora.
# ==============================================================================
def weather_layout(available=None):
    if available is None:
        available = all((OUTPUT / name).exists() for name in ['calidad_estaciones.csv', 'lluvia_diaria.csv'])
    if not available:
        return html.Section(html.P('Importa la calidad de estaciones en DuckDB y reinicia el dashboard.'),
                            className='chart')
    return html.Section([
        html.H2('Calidad de las estaciones meteorológicas'),
        incidence_definition(),
        dcc.Tabs(id='quality-tabs', value='map', className='section-tabs secondary-tabs', children=[
            dcc.Tab(label=label, value=value, className='nav-tab', selected_className='nav-tab-selected')
            for label, value in [('Mapa de estaciones', 'map'), ('Disponibilidad', 'availability'),
                                  ('Incidencias', 'incidents')]]),
        html.Div([html.Label('Magnitud del mapa', htmlFor='quality-variable', id='quality-variable-label'),
            dcc.Dropdown(id='quality-variable', options=[{'label': v, 'value': k} for k, v in WEATHER.items()],
                         value='precipitacion', clearable=False),
            html.P(id='quality-status', role='status')], id='quality-selector'),
        html.Div([dcc.Loading(html.Div(dcc.Graph(responsive=True, id='station-quality', config=MAP_CONFIG),
                                  id='station-quality-view')),
                  quality_notes('map')],
                 id='quality-panel-map', role='tabpanel'),
        html.Div([availability_controls(), quality_notes('availability')], id='quality-panel-availability', role='tabpanel', hidden=True),
        html.Div([html.H3('Estaciones con mayor proporción de incidencias'),
            dcc.Graph(responsive=True, id='quality-ranking', config={'displaylogo': False}),
            incidence_controls(),
            html.Details([html.Summary('Ver detalle por estación'),
                html.Div(id='quality-table', className='table-scroll')]), quality_notes('incidents')],
            id='quality-panel-incidents', role='tabpanel', hidden=True),
        html.Details([html.Summary('Cómo se interpreta la calidad'),
            html.P('Periodo y distritos: Filtros de la vista. Casillas publicadas H01–H24 por fecha de origen; '
                   'los meses sin archivo quedan fuera del denominador. Se evalúan magnitudes, no sensores físicos.'),
            html.P('Los límites existentes se aplican a temperatura, lluvia, humedad y viento. '
                   'Las demás variables requieren valor finito y bandera V. La magnitud 80 queda fuera. '
                   'Las filas originales repetidas cuentan como publicaciones, no mediciones únicas.')]),
    ], className='chart map-section')


def rain_layout(database=False):
    if not database and not (OUTPUT / 'lluvia_diaria.csv').exists():
        return html.Section(html.P('Ejecuta src/backend/dashboard_weather.py y reinicia el dashboard.'), className='chart')
    return html.Section([html.H2('Accidentes y precipitación'),
        html.P('Asociación descriptiva con mediciones de la misma hora, sin interpretación causal ni predicción anticipada.'),
        dcc.Graph(responsive=True, id='rain-comparison', config={'displaylogo': False}),
        html.Details([html.Summary('Ver recuentos por grupo'), html.Div(id='rain-table', className='table-scroll')]),
        html.P('Porcentaje = franjas con accidentes / franjas del grupo. Ausencia no equivale a lluvia cero. ' +
               ('Los negativos se presentan aparte.' if database else 'Los negativos y valores superiores a 300 mm se presentan aparte.'))],
        className='chart map-section')


# ==============================================================================
# PASO 1B: Navegar dentro de calidad conservando filtros y gráficas
# QUÉ: Mostrar mapa, disponibilidad o incidencias en paneles independientes.
# POR QUÉ: Evitamos apilar las tres vistas y reajustamos sus tamaños al mostrarlas.
# ==============================================================================
def register_quality_navigation(app):
    app.clientside_callback("""
        function(tab) {
            window.setTimeout(function() {window.dispatchEvent(new Event('resize'));}, 150);
            return [tab !== 'map', tab !== 'availability', tab !== 'incidents', tab === 'availability',
                    tab === 'incidents' ? 'Magnitud de incidencias' : 'Magnitud del mapa'];
        }
        """, Output('quality-panel-map', 'hidden'), Output('quality-panel-availability', 'hidden'),
        Output('quality-panel-incidents', 'hidden'), Output('quality-selector', 'hidden'), Output('quality-variable-label', 'children'),
        Input('quality-tabs', 'value'))

# ==============================================================================
# PASO 2: Aplicar el tema sin alterar datos ni categorías
# QUÉ: Dar formato común a gráficos y tablas con denominadores visibles.
# POR QUÉ: El modo oscuro debe conservar contraste y no ocultar las ausencias.
# ==============================================================================
def theme_figure(figure, theme, height=430):
    dark = theme == 'dark'
    surface = '#171B30' if dark else '#FFFFFF'
    figure.update_layout(template='plotly_dark' if dark else 'plotly_white',
        paper_bgcolor=surface, plot_bgcolor=surface, height=height,
        font={'color': '#eef0fa' if dark else '#37003A'},
        margin={'l': 30, 'r': 25, 't': 25, 'b': 35})
    figure.update_xaxes(automargin=True)
    figure.update_yaxes(automargin=True)
    figure.update_layout(legend={'orientation': 'h', 'y': -.3, 'x': 0})
    return figure


def data_table(frame, columns):
    headers = html.Thead(html.Tr([html.Th(label, scope='col') for key, label in columns]))
    rows = []
    for record in frame.to_dict('records'):
        cells = []
        for key, label in columns:
            value = record[key]
            cells.append(html.Td('—' if pd.isna(value) else f'{value:,.1f}' if isinstance(value, float) else str(value)))
        rows.append(html.Tr(cells))
    return html.Table([headers, html.Tbody(rows)])

# ==============================================================================
# PASO 3: Dibujar mapa y ranking con la misma selección
# QUÉ: Calcular porcentajes sobre las casillas publicadas por estación y variable.
# POR QUÉ: Sin registros no hay porcentaje; no se debe representar como cero válido.
# ==============================================================================

def incidence_definition():
    return html.Details([html.Summary('¿Qué significa una incidencia meteorológica?'),
        html.P('Es una casilla horaria publicada que no cumple las reglas de calidad. '
               'No es un accidente ni implica por sí sola una avería de la estación.'),
        html.Ul([html.Li(text) for text in [
            'Ausente: casilla vacía.', 'No finita: NaN o infinito.',
            'No numérica: texto que no se puede convertir en número.',
            'Anómala: fuera de los límites de plausibilidad definidos.',
            'Rechazada: bandera de validación distinta de V, tras superar las comprobaciones anteriores.']]),
        html.P('Cada casilla se cuenta una sola vez, en ese orden. Porcentaje de incidencias = '
               '100 × casillas no válidas / casillas publicadas. Por ejemplo, 6 de 24 = 25 %. '
               'Los archivos o meses ausentes no se añaden al denominador.'),
        html.P('Límites: temperatura −40 a 60 °C; precipitación 0 a 300 mm; humedad 0 a 100 %; '
               'viento 0 a 100 m/s. Son reglas de plausibilidad del proyecto. '
               'Dirección, presión y radiación no tienen límites adicionales en esta vista.')])


def empty_quality_figure(theme, message='Sin datos meteorológicos para esta selección'):
    figure = go.Figure()
    figure.add_annotation(text=message, x=.5, y=.5, xref='paper', yref='paper', showarrow=False)
    figure.update_xaxes(visible=False)
    figure.update_yaxes(visible=False)
    return theme_figure(figure, theme)


def station_map(values, stations, theme):
    if stations.empty or values.empty or not values.total.sum():
        return empty_quality_figure(theme)
    mapped = stations.merge(values.drop(columns='nombre', errors='ignore'), on='estacion', how='left', validate='one_to_one')
    magnitude = WEATHER[values.variable.iloc[0]]
    # Las capas deben ser disjuntas: gris solo para estaciones sin registros.
    missing = mapped.loc[mapped.validas_pct.isna()]
    revision = map_revision((stations.estacion.tolist(), values.to_dict('records'), theme))
    figure = go.Figure(go.Scattermap(uid='missing-' + revision, lat=missing.latitude, lon=missing.longitude,
        mode='markers', text=missing.nombre, customdata=missing[['estacion']].values,
        marker={'size': 12, 'color': '#8993aa'},
        hovertemplate='%{text} · Código %{customdata[0]}<br>' + magnitude + '<br>Sin registros para esta magnitud<extra></extra>', showlegend=False))
    measured = mapped.dropna(subset=['validas_pct'])
    figure.add_trace(go.Scattermap(uid='valid-' + revision, lat=measured.latitude, lon=measured.longitude,
        mode='markers', text=measured.nombre, customdata=measured[['validas_pct', 'total', 'estacion']].values,
        marker={'size': 15, 'color': measured.validas_pct, 'cmin': 0, 'cmax': 100,
                'colorscale': ['#F28C28', '#1E67C2'], 'showscale': True,
                'colorbar': {'title': '% válidas'}}, showlegend=False,
        hovertemplate='%{text} · Código %{customdata[2]:.0f}<br>' + magnitude + '<br>%{customdata[0]:.1f}% válidas<br>%{customdata[1]:,.0f} casillas publicadas<extra></extra>'))
    surface = '#171B30' if theme == 'dark' else '#FFFFFF'
    background = {'version': 8, 'sources': {}, 'layers': [
        {'id': 'background', 'type': 'background', 'paint': {'background-color': surface}}]}
    borders = {'source': DISTRICTS, 'sourcetype': 'geojson', 'type': 'line',
               'color': '#68738f', 'line': {'width': 1}, 'below': 'traces'}
    figure.update_layout(map={'style': background, 'layers': [borders],
                             'center': {'lat': 40.47, 'lon': -3.69}, 'zoom': 9},
                          datarevision=revision, dragmode=False,
                          meta={'map_bounds': map_bounds(DISTRICTS)}, map_uirevision='station-camera')
    theme_figure(figure, theme, 500)
    # Reservar siempre el mismo espacio para la escala, sin encoger el mapa.
    figure.update_layout(margin={'l': 0, 'r': 100, 't': 15, 'b': 0, 'autoexpand': False})
    return figure


def quality_figures(grouped, stations, variable, theme):
    values = grouped.loc[grouped.variable.eq(variable)].merge(
        stations[['estacion', 'nombre', 'distrito']], on='estacion', validate='many_to_one')
    values['incidencias_pct'] = 100 - values.validas_pct
    ranking = values.sort_values('incidencias_pct', ascending=True).tail(10)
    bars = go.Figure(go.Bar(x=ranking.incidencias_pct.tolist(), y=ranking.nombre.tolist(),
        orientation='h', marker_color='#F28C28', hovertemplate='%{y}<br>%{x:.1f}% incidencias<extra></extra>'))
    bars.update_xaxes(title='Casillas con incidencias (%)', range=[0, 100])
    if values.empty:
        bars = empty_quality_figure(theme)
    return station_map(values, stations, theme), theme_figure(bars, theme), values


# ==============================================================================
# PASO 3B: Explorar la disponibilidad de una magnitud y estaciones concretas
# QUÉ: Sustituir la matriz por barras con filtros propios de variable y estaciones.
# POR QUÉ: Permite comparar una magnitud sin mezclar siete columnas simultáneas.
# ==============================================================================
def availability_controls():
    return html.Div([
        html.H3('Disponibilidad válida por estación'),
        html.P('Elige una magnitud y las estaciones que quieras comparar. '
               'Se mantienen el periodo y los distritos de arriba.'),
        html.Label('Magnitud de disponibilidad', htmlFor='availability-variable'),
        dcc.Dropdown(id='availability-variable', options=[{'label': v, 'value': k} for k, v in WEATHER.items()],
                     value='precipitacion', clearable=False),
        html.Label('Estaciones que comparar', htmlFor='availability-stations'),
        dcc.Dropdown(id='availability-stations', options=[], value=None, multi=True,
                     placeholder='Selecciona estaciones'),
        dcc.Loading([html.P(id='availability-status', role='status'),
            dcc.Graph(responsive=True, id='quality-availability', config={'displaylogo': False})])], className='availability-controls')


def availability_view(grouped, stations, variable, selected, theme):
    stations = stations.loc[stations.estacion.isin(selected or [])]
    measured = grouped.loc[grouped.variable.eq(variable), ['estacion', 'validas_pct', 'total']]
    values = stations.merge(measured, on='estacion', how='left', validate='one_to_one')
    values = values.sort_values('validas_pct', ascending=True, na_position='first')
    figure = go.Figure(go.Bar(x=values.validas_pct.tolist(), y=values.nombre.tolist(),
        orientation='h', marker_color='#1E67C2', customdata=values[['total']].values,
        hovertemplate='%{y}<br>%{x:.1f}% válidas<br>%{customdata[0]:,.0f} casillas publicadas<extra></extra>'))
    figure.update_xaxes(title='Mediciones válidas sobre casillas publicadas (%)', range=[0, 100])
    figure.update_yaxes(automargin=True)
    missing = values.loc[values.validas_pct.isna(), 'nombre'].tolist()
    status = (f"{WEATHER[variable]} · {len(values)} estaciones seleccionadas. "
              + ('Sin registros: ' + ', '.join(missing) + '.' if missing else ''))
    if values.empty or values.validas_pct.isna().all():
        figure.add_annotation(text='Sin datos evaluables para esta selección', showarrow=False,
                              x=.5, y=.5, xref='paper', yref='paper')
    return theme_figure(figure, theme, max(330, min(560, 110 + 22 * len(values)))), status


def register_availability(app, load_quality, load_catalog):
    @app.callback(Output('availability-stations', 'options'), Output('availability-stations', 'value'),
        Input('districts', 'value'), State('availability-stations', 'value'))
    def station_options(districts, current):
        catalog = load_catalog()
        stations = catalog.loc[catalog.distrito.isin(districts or [])]
        codes = stations.estacion.tolist()
        options = [{'label': row.nombre, 'value': row.estacion} for row in stations.itertuples()]
        selected = codes if current is None else [code for code in current if code in codes]
        if current and not selected:
            selected = codes
        return options, selected
    @app.callback(Output('quality-availability', 'figure'), Output('availability-status', 'children'),
        Output('quality-availability', 'style'),
        Input('dates', 'start_date'), Input('dates', 'end_date'), Input('districts', 'value'),
        Input('availability-variable', 'value'), Input('availability-stations', 'value'), Input('theme', 'value'))
    def availability(start, end, districts, variable, selected, theme):
        grouped, stations = quality_data(load_quality(start, end), load_catalog(), start, end, districts)
        figure, status = availability_view(grouped, stations, variable, selected, theme)
        count = len(stations.loc[stations.estacion.isin(selected or [])])
        # Una fila por estación evita solapar etiquetas al ampliar la selección.
        return figure, status, {'--graph-height': f'{max(350, 140 + 28 * count)}px'}

# ==============================================================================
# PASO 4: Mostrar lluvia con recuentos y denominadores del panel
# QUÉ: Conservar cuatro grupos, incluido el de valores inválidos, y proporciones.
# POR QUÉ: Un grupo sin casillas no tiene una proporción estimable.
# ==============================================================================
def rain_view(summary, theme):
    figure = go.Figure(go.Bar(x=summary.estado.tolist(), y=summary.proporcion.tolist(),
        customdata=summary[['accidentes', 'franjas', 'positivas']].values,
        marker_color=['#1E67C2', '#202E92', '#F28C28', '#8993aa'],
        hovertemplate='%{x}<br>%{y:.2f}% franjas positivas<br>%{customdata[0]} accidentes'
                      '<br>%{customdata[1]} franjas<extra></extra>'))
    figure.update_yaxes(title='Franjas con accidentes (%)', rangemode='tozero', automargin=True)
    if not summary.franjas.sum():
        figure.add_annotation(text='Sin datos para esta selección', showarrow=False, x=.5, y=.5, xref='paper', yref='paper')
    columns = [('estado', 'Precipitación'), ('accidentes', 'Accidentes'), ('franjas', 'Franjas'),
               ('positivas', 'Franjas con accidentes'), ('proporcion', 'Franjas con accidentes (%)')]
    return theme_figure(figure, theme), data_table(summary, columns)

# ==============================================================================
# PASO 5: Cargar agregados una vez y registrar la interacción
# QUÉ: Reutilizar los filtros superiores y leer solo CSV preparados al arrancar.
# POR QUÉ: Los callbacks no deben releer originales ni ejecutar Spark.
# ==============================================================================
def register_weather(app, output=OUTPUT, has_quality=None):
    if output is None:
        from dashboard_database import rain_by_day, station_quality, stations

        def load_rain(start, end, districts):
            return rain_by_day(start, end, districts or [])

        app.callback(Output('rain-comparison', 'figure'), Output('rain-table', 'children'),
            Input('dates', 'start_date'), Input('dates', 'end_date'),
            Input('districts', 'value'), Input('theme', 'value'))(
            lambda start, end, districts, theme:
                rain_view(rain_summary(load_rain(start, end, districts), start, end, districts), theme))
        if has_quality:
            register_station_quality(app, station_quality, lambda: station_catalog(stations()))
        return

    paths = [output / 'calidad_estaciones.csv', output / 'lluvia_diaria.csv']
    if not all(path.exists() for path in paths):
        return
    quality, rain = [pd.read_csv(path, dtype={'fecha': str}) for path in paths]
    register_station_quality(app, lambda start, end: quality, station_catalog)
    app.callback(Output('rain-comparison', 'figure'), Output('rain-table', 'children'),
        Input('dates', 'start_date'), Input('dates', 'end_date'),
        Input('districts', 'value'), Input('theme', 'value'))(
        lambda start, end, districts, theme: rain_view(rain_summary(rain, start, end, districts), theme))


def register_station_quality(app, load_quality, load_catalog):
    register_quality_navigation(app)
    register_availability(app, load_quality, load_catalog)
    register_incidence_timeline(app, load_quality, load_catalog)
    @app.callback(Output('station-quality-view', 'children'),
        Output('quality-ranking', 'figure'), Output('quality-table', 'children'), Output('quality-status', 'children'),
        Input('dates', 'start_date'), Input('dates', 'end_date'), Input('districts', 'value'),
        Input('quality-variable', 'value'), Input('theme', 'value'))
    def quality_view(start, end, districts, variable, theme):
        grouped, stations = quality_data(load_quality(start, end), load_catalog(), start, end, districts)
        map_fig, ranking, values = quality_figures(grouped, stations, variable, theme)
        columns = [('nombre', 'Estación'), ('distrito', 'Distrito'), ('total', 'Casillas publicadas'), ('validas_pct', 'Válidas (%)')]
        for state, label in zip(STATES[1:], ['Ausentes', 'No finitas', 'No numéricas', 'Anómalas', 'Rechazadas']):
            values[state + '_pct'] = 100 * values[state] / values.total
            columns.append((state + '_pct', label + ' (%)'))
        status = (f'{len(stations)} estaciones del catálogo · {int(values.total.sum()):,} casillas publicadas '
                  f'para {WEATHER[variable]}. '
                  + ('Sin datos para esta selección.' if values.empty else
                     'Gris en el mapa: sin registros, calidad no evaluable.'))
        # Renovar solo el mapa: no reutilizar puntos ni tooltips de otra magnitud.
        return refreshed_map(map_fig, 'station-quality'), ranking, data_table(values, columns), status


# ==============================================================================
# PASO 6: Consultar la evolución temporal de los estados de calidad
# QUÉ: Ofrecer frecuencia propia y mostrar cada incidencia con su denominador.
# POR QUÉ: El ranking global puede ocultar episodios de pérdida de disponibilidad.
# ==============================================================================
def incidence_controls():
    return html.Div([
        html.H3('Evolución temporal de incidencias'),
        html.P('Usa el periodo, los distritos y la magnitud de incidencias. '
               'Los extremos pueden ser periodos parciales. Sin publicaciones no hay porcentaje.'),
        html.Label('Agrupación de incidencias', htmlFor='quality-frequency'),
        dcc.Dropdown(id='quality-frequency', options=[
            {'label': name.capitalize(), 'value': name} for name in ['semanal', 'mensual', 'anual']],
            value='mensual', clearable=False),
        dcc.Loading([html.P(id='quality-timeline-status', role='status'),
            dcc.Graph(id='quality-timeline', responsive=True, config={'displaylogo': False})])])


# ==============================================================================
# PASO 7: Representar porcentajes ponderados sin unir periodos sin publicaciones
# QUÉ: Dibujar estados exclusivos y mostrar recuentos en cada punto.
# POR QUÉ: Un hueco de fuente no debe aparecer como una mejora de calidad.
# ==============================================================================
def incidence_figure(series, theme):
    figure = go.Figure()
    labels = ['Ausentes', 'No finitas', 'No numéricas', 'Anómalas', 'Rechazadas']
    colors = ['#8993aa', '#b69bff', '#32b5ad', '#F28C28', '#ef657a']
    for state, label, color in zip(STATES[1:], labels, colors):
        figure.add_trace(go.Scatter(x=series.periodo.tolist(), y=series[state + '_pct'].tolist(),
            name=label, mode='lines+markers', connectgaps=False, line={'color': color},
            customdata=series[[state, 'total']].values,
            hovertemplate='%{x|%d/%m/%Y}<br>%{y:.2f}%<br>%{customdata[0]:,.0f} incidencias'
                          '<br>%{customdata[1]:,.0f} casillas publicadas<extra>%{fullData.name}</extra>'))
    figure.update_yaxes(title='Casillas con incidencias (%)', range=[0, 100])
    figure.update_xaxes(title='Inicio del periodo (semana: lunes)')
    total = int(series.total.sum())
    status = f'{total:,} casillas publicadas en la selección.'
    if not total:
        status = 'Sin datos evaluables para esta selección.'
        figure.add_annotation(text=status, x=.5, y=.5, xref='paper', yref='paper', showarrow=False)
    return theme_figure(figure, theme), status


# ==============================================================================
# PASO 8: Conectar filtros con agregados cargados al iniciar Dash
# QUÉ: Actualizar únicamente la figura temporal de calidad.
# POR QUÉ: La consulta no necesita Spark ni releer las fuentes originales.
# ==============================================================================
def register_incidence_timeline(app, load_quality, load_catalog):
    @app.callback(Output('quality-timeline', 'figure'), Output('quality-timeline-status', 'children'),
        Input('dates', 'start_date'), Input('dates', 'end_date'), Input('districts', 'value'),
        Input('quality-variable', 'value'), Input('quality-frequency', 'value'), Input('theme', 'value'))
    def timeline(start, end, districts, variable, frequency, theme):
        series = quality_timeline(load_quality(start, end), load_catalog(), start, end, districts, variable, frequency)
        return incidence_figure(series, theme)


# ==============================================================================
# PASO 9: Explicar la fuente y el denominador de cada subpestaña
# QUÉ: Mantener las notas junto a la gráfica a la que corresponden.
# POR QUÉ: La calidad de publicaciones no usa el denominador de accidentes.
# ==============================================================================
def quality_notes(view):
    details = {
        'map': 'Color: porcentaje de casillas válidas para la magnitud elegida. Gris: sin registros evaluables. Los distritos sin estación propia no reciben calidad imputada.',
        'availability': 'Cada barra usa las casillas publicadas de la estación y magnitud seleccionadas. Sin registros no significa 0 % válido. El selector de estaciones limita esta gráfica.',
        'incidents': 'Ranking: diez estaciones con mayor porcentaje de incidencias de la magnitud elegida. Evolución: estados exclusivos ponderados por publicaciones, con semana iniciada en lunes. Periodos sin publicaciones quedan como huecos; extremos posiblemente parciales.',
    }
    texts = ['Fuente: publicaciones horarias municipales H01–H24 y catálogo municipal de estaciones; selección de 21 estaciones del dashboard.',
             'Fecha de origen del archivo; los meses sin publicación quedan fuera del denominador. No se usa el panel de accidentes para medir calidad.',
             details[view]]
    if view == 'map':
        texts.append('Cartografía: polígonos oficiales locales de distritos de Madrid.')
    return html.Details([html.Summary('Fuentes y criterios de esta vista'), *[html.P(text) for text in texts]])
