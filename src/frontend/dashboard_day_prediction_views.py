"""Resultado diario en Predicción y contraste de la hora elegida en Acumulación."""
from datetime import datetime
import logging
import json
import pandas as pd
import plotly.graph_objects as go
from dash import dcc, html
from dashboard_day_prediction import predict_whole_day, ROOT
from dashboard_weather_views import data_table

DISTRICTS = json.loads((ROOT / 'config/districts.json').read_text())['distritos']

LABELS = {'calendario': 'Predicción basada en datos de calendario',
          'meteorologia': 'Probabilidad basada en datos meteorológicos'}


# ==============================================================================
# PASO 1: Ofrecer el día completo sin repetir el clima de una hora durante todo el día
# QUÉ: Añadir un botón y una comparación meteorológica histórica opcional.
# POR QUÉ: Las entradas manuales de la consulta horaria no describen 24 mediciones.
# ==============================================================================
def day_prediction_controls():
    return html.Div([html.H3('Día completo'),
        html.P('Usa la fecha elegida arriba y selecciona aquí uno o varios distritos. El campo Hora y las cuatro magnitudes '
               'manuales se usan solo en la consulta de una hora.'),
        html.Label('Distritos del día completo', htmlFor='predict-day-districts'),
        dcc.Dropdown(id='predict-day-districts', multi=True, value=[1],
            options=[{'label': name, 'value': int(code)} for code, name in DISTRICTS.items()],
            placeholder='Selecciona uno o varios distritos'),
        dcc.Checklist(id='predict-day-weather', options=[{'label':
            'Comparar también con meteorología histórica de cada hora (retrospectivo)', 'value': 'historica'}], value=[]),
        html.Button('Predecir día completo', id='predict-day-run', n_clicks=0)])


# ==============================================================================
# PASO 2: Mostrar el día como probabilidades horarias, sin inventar una conjunta
# QUÉ: Dibujar una curva por modelo y los resultados de todas las horas.
# POR QUÉ: Sumar probabilidades no da la probabilidad de accidente del día.
# ==============================================================================
def day_figure(records, theme):
    figure = go.Figure()
    districts = sorted({row.get('distrito', 1) for row in records})
    for district in districts:
        selected = [row for row in records if row.get('distrito', 1) == district]
        for name, label in LABELS.items():
            available = [row for row in selected if name in row]
            if available:
                figure.add_trace(go.Scatter(x=[row['hora'] for row in available],
                    y=[100 * row[name] for row in available], mode='lines+markers',
                    name=DISTRICTS[str(district)] + ' · ' + label,
                    showlegend=len(districts) <= 3,
                    hovertemplate='%{x}<br>%{y:.2f} %<extra>%{fullData.name}</extra>'))
    figure.update_layout(template='plotly_dark' if theme == 'dark' else 'plotly_white',
        paper_bgcolor='#171B30' if theme == 'dark' else '#FFFFFF',
        plot_bgcolor='#171B30' if theme == 'dark' else '#FFFFFF',
        margin={'l': 45, 'r': 20, 't': 25, 'b': 100},
        legend={'orientation': 'h', 'y': -.35}, yaxis_title='Probabilidad horaria (%)')
    figure.update_yaxes(rangemode='tozero', automargin=True)
    figure.update_xaxes(title='Hora local y offset UTC', tickangle=-45, automargin=True)
    return figure


def day_table(records):
    values = []
    models = [name for name in LABELS if any(name in row for row in records)]
    for row in records:
        value = {'distrito': DISTRICTS[str(row.get('distrito', 1))], 'hora': row['hora'], 'accidentes': row['accidentes'] if row['accidentes'] is not None else 'Sin dato'}
        for name in models:
            value[name] = 100 * row[name] if name in row else None
            value['decision_' + name] = ('Accidente' if row['decision_' + name] else 'Sin accidente') if name in row else 'Sin predicción'
            match = row.get('acierto_' + name)
            value['acierto_' + name] = ('Sin evaluar' if match is None else ('Sí' if match else 'No')) if name in row else 'Sin predicción'
        value['imputadas'] = ', '.join(row['imputadas']) or 'Ninguna'
        values.append(value)
    columns = [('distrito', 'Distrito'), ('hora', 'Hora'), ('accidentes', 'Accidentes registrados')]
    for name in models:
        columns += [(name, LABELS[name] + ' (%)'), ('decision_' + name, 'Decisión ' + name),
                    ('acierto_' + name, 'Coincide ' + name)]
    if 'meteorologia' in models:
        columns.append(('imputadas', 'Magnitudes imputadas'))
    return data_table(pd.DataFrame(values), columns)


# ==============================================================================
# PASO 3: Calcular solo por botón y conservar el escenario diario para el mapa
# QUÉ: Mostrar filas, horas evaluables y aciertos de cada modelo.
# POR QUÉ: La ausencia de observación no debe contabilizarse como acierto o fallo.
# ==============================================================================
def compute_day_prediction(district, date, with_weather, theme, predictor=predict_whole_day):
    try:
        snapshot = predictor(district, date, with_weather)
        rows = snapshot['rows']
        known = sum(row['accidentes'] is not None for row in rows)
        notes = []
        for name, label in LABELS.items():
            if rows and name in rows[0]:
                correct = sum(row['acierto_' + name] is True for row in rows)
                notes.append(html.P(f'{label}: {correct} coincidencias en {known} casillas distrito-hora con dato observado.'))
        if not known:
            notes = [html.P('Sin observaciones históricas para este día: las predicciones no se pueden evaluar todavía.')]
        mode = ('Comparación retrospectiva con mediciones históricas de cada hora.' if with_weather else
                'Probabilidades basadas solo en calendario; no se consultan mediciones meteorológicas futuras.')
        content = html.Div([html.H3(f'Predicciones de {date} · {len(snapshot.get("distritos", [snapshot["distrito"]]))} distritos'),
            html.P(f'{len({row["instante"] for row in rows})} horas físicas · {len(rows)} predicciones distrito-hora. {mode}'),
            html.P('Son probabilidades por hora, no una probabilidad conjunta de todo el día.'),
            dcc.Graph(id='predict-day-figure', figure=day_figure(rows, theme), responsive=True,
                      config={'displaylogo': False}),
            *notes, html.Div(day_table(rows), className='table-scroll'),
            html.P('Las decisiones usan los umbrales guardados. Las observaciones se consultan después de predecir. '
                   '2019–2024: entrenamiento; 2025: validación; 2026: evaluación final puntual. '
                   'El resumen de un día no sustituye la evaluación global.')])
        return content, snapshot, not bool(known)
    except ValueError as error:
        return html.P(str(error), role='alert'), None, True
    except Exception:
        logging.exception('Error de predicción diaria')
        return html.P('No se pudo calcular el día. Revisa modelos, datos y Java/Spark en la terminal.', role='alert'), None, True


# ==============================================================================
# PASO 4: Reutilizar la predicción diaria al mover el deslizador del mapa
# QUÉ: Elegir por instante absoluto las probabilidades del escenario calculado.
# POR QUÉ: No mezclar esta comparación con predicciones Poisson de otra ejecución.
# ==============================================================================
def computed_day_hour(snapshot, data, step):
    if not snapshot or snapshot.get('scope') != 'dia' or not data or snapshot['fecha'] != data.get('date'):
        return None
    if not step or step > len(data.get('labels', [])):
        return 'Predicción diaria vinculada. Avanza la reproducción para comprobar una hora.', None
    label = data['labels'][int(step) - 1]
    instant = int(datetime.strptime(data['date'] + ' ' + label, '%Y-%m-%d %H:%M %z').timestamp())
    rows = [row for row in snapshot['rows'] if row['instante'] <= instant]
    status = (f"Predicciones publicadas de {data['date']} · histórico hasta {label} · "
              f"{len(rows)} registros distrito-hora. Las horas anteriores se conservan.")
    return status, day_table(rows)


# ==============================================================================
# PASO 5: Conservar predicciones calculadas por fecha durante la sesión
# QUÉ: Acumular distritos y horas sin duplicar la misma clave al recalcular.
# POR QUÉ: Consultar otro distrito no debe borrar el histórico ya generado.
# ==============================================================================
def merge_prediction_history(history, snapshot):
    history = dict(history or {})
    if not snapshot or snapshot.get('scope') != 'dia':
        return history
    date = snapshot['fecha']
    previous = history.get(date, {})
    records = {}
    for source in [previous, snapshot]:
        for row in source.get('rows', []):
            code = row.get('distrito', source.get('distrito'))
            records[(int(code), row['instante'])] = dict(row, distrito=int(code))
    rows = sorted(records.values(), key=lambda row: (row['instante'], row['distrito']))
    districts = sorted({row['distrito'] for row in rows})
    history[date] = dict(snapshot, distritos=districts, rows=rows)
    return history
