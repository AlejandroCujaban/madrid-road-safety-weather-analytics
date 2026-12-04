"""Histórico de predicciones calculadas, integrado en Acumulación diaria."""
from dash import Input, Output, State, ctx, dcc, html
from dashboard_day_prediction_views import computed_day_hour


# ==============================================================================
# PASO 1: Mostrar solo predicciones que el usuario haya calculado para ese día
# QUÉ: Mantener una tabla histórica sin selector de modelos o ejecuciones.
# POR QUÉ: No ofrecer consultas a resultados que no forman parte de la predicción.
# ==============================================================================
def history_layout():
    return html.Details([
        html.Summary('Predicciones publicadas de este día'),
        dcc.Store(id='replay-history-progress', storage_type='session', data={}),
        html.P('El histórico conserva durante esta sesión los distritos predichos y las horas ya reproducidas. '
               'Retroceder o pausar no borra filas; Reiniciar vuelve al comienzo de la reproducción.'),
        html.P(id='stream-status', role='status'),
        html.Div(id='stream-table', className='table-scroll'),
        html.Details([html.Summary('Fuente y criterios del contraste'),
            html.P('Predicciones calculadas en la pestaña Predicción, conservadas durante esta sesión. '
                   'Cada fila identifica distrito, hora, probabilidad, decisión y coincidencia con el registro. '
                   'Las observaciones ausentes quedan sin evaluar. No se inicia Spark ni se consulta otro modelo al reproducir.')])],
        id='replay-comparison', open=True, hidden=True, className='chart')


# ==============================================================================
# PASO 2: Mantener la hora más avanzada para conservar el historial visible
# QUÉ: Retener el progreso por fecha y reiniciarlo solo con el botón Reiniciar.
# POR QUÉ: Mover el deslizador hacia atrás no debe borrar el contraste ya mostrado.
# ==============================================================================
def history_view(history, data, step, progress, reset=False):
    progress = dict(progress or {})
    date = (data or {}).get('date')
    snapshot = (history or {}).get(date)
    if not snapshot or not snapshot.get('rows'):
        return True, '', None, progress
    maximum = len(data.get('labels', []))
    reached = 0 if reset else max(progress.get(date, 0), int(step or 0))
    progress[date] = min(reached, maximum)
    content = computed_day_hour(snapshot, data, progress[date])
    if content is None:
        return True, '', None, progress
    return False, *content, progress


# ==============================================================================
# PASO 3: Actualizar únicamente con los controles de reproducción existentes
# QUÉ: Reutilizar el histórico calculado en el navegador, sin un temporizador nuevo.
# POR QUÉ: La tabla solo existe cuando hay predicciones para el día del mapa.
# ==============================================================================
def register_history(app):
    @app.callback(Output('replay-comparison', 'hidden'), Output('stream-status', 'children'),
        Output('stream-table', 'children'), Output('replay-history-progress', 'data'),
        Input('day-data', 'data'), Input('day-step', 'value'), Input('predict-history', 'data'),
        Input('day-reset', 'n_clicks'), State('replay-history-progress', 'data'))
    def update(data, step, history, reset, progress):
        # Un día nuevo llega antes de que el control del mapa restablezca su hora.
        current_step = 0 if ctx.triggered_id == 'day-data' else step
        return history_view(history, data, current_step, progress, ctx.triggered_id == 'day-reset')
