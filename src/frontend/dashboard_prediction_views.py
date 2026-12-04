"""Formulario independiente para comparar dos regresiones Spark ML guardadas."""
import json
import logging
from dash import Input, Output, State, ctx, dcc, html
from dashboard_prediction import LIMITS, predict_scenario, scenario_row, ROOT, observed_hour, compare_outcome

from dashboard_day_prediction import predict_whole_day
from dashboard_day_prediction_views import day_prediction_controls, compute_day_prediction, merge_prediction_history

MODEL_LABELS = {'calendario': 'Predicción basada en datos de calendario',
                'meteorologia': 'Probabilidad basada en datos meteorológicos'}

LABELS = {'temperatura': 'Temperatura (°C)', 'precipitacion': 'Precipitación (mm)',
          'humedad_relativa': 'Humedad relativa (%)', 'velocidad_viento': 'Viento (m/s)'}


# ==============================================================================
# PASO 1: Separar los controles del escenario de los filtros descriptivos
# QUÉ: Elegir una casilla y sus cuatro magnitudes meteorológicas opcionales.
# POR QUÉ: Los filtros generales no definen una consulta individual del modelo.
# ==============================================================================
def prediction_layout():
    districts = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    return html.Section([
        html.H2('Predicción interactiva'),
        html.P('Probabilidad de al menos un accidente registrado en un distrito durante una hora.'),
        html.P('Escenario meteorológico retrospectivo: usa mediciones de la misma hora. '
               'No es una predicción anticipada ni demuestra causalidad.'),
        html.Div([
            html.Div([html.Label('Distrito', htmlFor='predict-district'), dcc.Dropdown(
                id='predict-district', options=[{'label': name, 'value': int(code)}
                    for code, name in districts.items()], value=1, clearable=False)]),
            html.Div([html.Label('Fecha local', htmlFor='predict-date'), dcc.DatePickerSingle(
                id='predict-date', date='2026-03-15', display_format='DD/MM/YYYY')]),
            html.Div([html.Label('Hora local (0–23)', htmlFor='predict-hour'),
                dcc.Input(id='predict-hour', type='number', min=0, max=23, step=1, value=12)]),
            *weather_inputs()], className='filters prediction-controls'),
        html.P('En la consulta de una hora se rechazan horas inexistentes o repetidas de Europe/Madrid. El día completo conserva sus 23, 24 o 25 horas físicas. '
               'Una variable vacía se imputa con la media aprendida en 2019–2024; cero lluvia es un valor observado.'),
        html.Button('Calcular probabilidades de una hora', id='predict-run', n_clicks=0),
        day_prediction_controls(),
        dcc.Loading(html.Div(id='predict-result', role='status', **{'aria-live': 'polite'})),
        dcc.Store(id='predict-computed'),
        dcc.Store(id='predict-history', storage_type='session', data={}),
        html.Button('Ver este día en Acumulación diaria', id='predict-show-replay',
                    n_clicks=0, disabled=True),
        html.Details([html.Summary('Fuentes y criterios de esta vista'),
            html.P('Pipelines guardados: regresión logística de calendario (03.1) y meteorológica (04.1). '
                   'Entrenados en 2019–2024 y evaluados en 2025; 2026 reservado. '
                   'La diferencia es entre modelos, no un efecto causal del clima.'),
            html.P('La consulta de una hora usa un escenario manual. En el día completo, calendario no consulta clima; la comparación meteorológica opcional lee las mediciones horarias del panel guardado. '
                   'La primera consulta carga Spark y los modelos; las siguientes los reutilizan.')])], className='chart')


def weather_inputs():
    return [html.Div([html.Label(LABELS[name], htmlFor='predict-' + name),
        dcc.Input(id='predict-' + name, type='number', min=limits[0], max=limits[1],
                  placeholder='Sin medición', debounce=True)]) for name, limits in LIMITS.items()]


# ==============================================================================
# PASO 2: Mostrar resultados solo del escenario solicitado con el botón
# QUÉ: Validar antes de iniciar Spark y mostrar probabilidades y diferencia.
# POR QUÉ: Evitar resultados aparentes para entradas inválidas o consultas fallidas.
# ==============================================================================
def compute_prediction(district, date, hour, weather, predictor=predict_scenario, observer=observed_hour):
    try:
        scenario_row(district, date, hour, weather)
        result = predictor(district, date, hour, weather)
        observed = observer(district, date, hour)
        snapshot = {'distrito': district, 'fecha': date, 'hora': int(hour)}
        content = scenario_display(snapshot, weather, result, observed)
    except ValueError as error:
        return html.P(str(error), role='alert'), None, True
    except Exception:
        logging.exception('Error de inferencia del dashboard')
        return html.P('No se pudo consultar los modelos. Revisa Java/Spark y las rutas de modelos; '
                      'el detalle está en la terminal.', role='alert'), None, True
    return content, snapshot, observed is None


def prediction_result(district, date, hour, weather, predictor=predict_scenario):
    return compute_prediction(district, date, hour, weather, predictor)[0]


def scenario_display(snapshot, weather, result, observed):
    cards = [(MODEL_LABELS[name], f"{100 * result[name]:.2f} %")
             for name in ['calendario', 'meteorologia']]
    cards.append(('Diferencia entre modelos', f"{result['diferencia_pp']:+.2f} puntos porcentuales"))
    return html.Div([
        html.P(f"Escenario calculado: distrito {snapshot['distrito']} · {snapshot['fecha']} · "
               f"{snapshot['hora']:02d}:00 Europe/Madrid."),
        html.P('Entradas calculadas: ' + ' · '.join(LABELS[name] + ': ' +
            ('sin medición' if weather.get(name) is None else str(weather[name])) for name in LIMITS)),
        html.Div([html.Article([html.P(label), html.Strong(value)], className='metric')
                  for label, value in cards], className='metrics'),
        html.P('Imputadas con medias de entrenamiento: ' + ', '.join(result['imputadas'])
               if result['imputadas'] else 'Las cuatro magnitudes fueron introducidas por el usuario.'),
        outcome_display(result, observed, snapshot['fecha'])])


# ==============================================================================
# PASO 2B: Contrastar la decisión con accidentes de esa hora, no con el acumulado
# QUÉ: Mostrar la decisión binaria y su coincidencia con el registro histórico.
# POR QUÉ: El acumulado diario puede ser positivo aunque la hora objetivo sea cero.
# ==============================================================================
def outcome_display(result, observed, date):
    if observed is None:
        return html.P('Sin resultado histórico disponible para esa hora. No se puede comprobar el acierto.')
    rows = compare_outcome(result, observed)
    items = []
    for row in rows:
        decision = 'al menos un accidente' if row['decision'] else 'ningún accidente'
        verdict = 'Coincide con lo registrado' if row['acierto'] else 'No coincide con lo registrado'
        items.append(html.Li(f"{MODEL_LABELS[row['modelo']]}: {decision}. {verdict}. "
                            f"Umbral guardado: {100 * row['umbral']:.2f} %."))
    year = int(str(date)[:4])
    period = {2025: 'Periodo de validación (2025).', 2026: 'Evaluación final puntual (2026).'}.get(
        year, 'Periodo de entrenamiento (2019–2024); no mide generalización.' if 2019 <= year <= 2024
        else 'Fecha fuera de los periodos de evaluación definidos.')
    return html.Section([html.H3('¿Coincidió con lo que ocurrió?'),
        html.P(f"Se registraron {observed['accidentes']} accidentes en ese distrito y esa hora."),
        html.Ul(items), html.P(period),
        html.P('La comparación meteorológica usa el escenario introducido, que puede diferir del clima real. '
               'Un caso no resume la precisión global del modelo. El mapa muestra el acumulado del día; '
               'el acierto se compara con los accidentes de la hora elegida.')])


# ==============================================================================
# PASO 3: Consultar exclusivamente al pulsar el botón
# QUÉ: Mantener las entradas como State y el resultado dentro de la pestaña.
# POR QUÉ: Editar un campo no lanza Spark ni cambia otras gráficas.
# ==============================================================================
def register_prediction(app, predictor=predict_scenario, observer=observed_hour, day_predictor=predict_whole_day):
    @app.callback(Output('predict-result', 'children'), Output('predict-computed', 'data'),
        Output('predict-show-replay', 'disabled'), Input('predict-run', 'n_clicks'),
        Input('predict-day-run', 'n_clicks'),
        State('predict-district', 'value'), State('predict-date', 'date'), State('predict-hour', 'value'),
        State('predict-day-weather', 'value'), State('theme', 'value'),
        State('predict-day-districts', 'value'),
        *[State('predict-' + name, 'value') for name in LIMITS], prevent_initial_call=True)
    def calculate(clicks, day_clicks, district, date, hour, day_weather, theme, day_districts, *values):
        if ctx.triggered_id == 'predict-day-run':
            return compute_day_prediction(day_districts, date, 'historica' in (day_weather or []), theme, day_predictor)
        return compute_prediction(district, date, hour, dict(zip(LIMITS, values)), predictor, observer)

    app.callback(Output('predict-history', 'data'), Input('predict-computed', 'data'),
        State('predict-history', 'data'), prevent_initial_call=True)(
            lambda snapshot, history: merge_prediction_history(history, snapshot))

    @app.callback(Output('dashboard-tabs', 'value'), Output('map-date', 'date'),
        Output('prediction-replay-context', 'children'), Input('predict-show-replay', 'n_clicks'),
        State('predict-computed', 'data'), prevent_initial_call=True)
    def show_replay(clicks, snapshot):
        from dash.exceptions import PreventUpdate
        if not clicks or not snapshot:
            raise PreventUpdate
        return replay_link(snapshot)


# ==============================================================================
# PASO 4: Abrir el mismo día histórico desde el resultado calculado
# QUÉ: Enlazar la fecha y recordar distrito y hora objetivo junto a la reproducción.
# POR QUÉ: Editar después el formulario no debe enlazar a una predicción sin calcular.
# ==============================================================================
def replay_link(snapshot):
    districts = json.loads((ROOT / 'config/districts.json').read_text())['distritos']
    if snapshot.get('scope') == 'dia':
        return 'replay', snapshot['fecha'], (
            f"Predicción diaria vinculada: {', '.join(districts[str(code)] for code in snapshot.get('distritos', [snapshot['distrito']]))} · {snapshot['fecha']}. "
            'La tabla conserva el histórico de las horas reproducidas para los distritos predichos.')
    message = (f"Predicción vinculada: {districts[str(snapshot['distrito'])]} · {snapshot['fecha']} · "
               f"hora objetivo {snapshot['hora']:02d}:00. Reproduce hasta esa hora para verla incluida. "
               'El contraste del acierto está en la pestaña Predicción.')
    return 'replay', snapshot['fecha'], message
