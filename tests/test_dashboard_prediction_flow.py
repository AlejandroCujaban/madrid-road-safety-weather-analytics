"""Recorrido HTTP sintético: día multidistrito, histórico y mapa de acumulación."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd
from dashboard import create_app
from dashboard_day_prediction import day_scenarios, day_comparison
from dashboard_maps import register_maps
from dashboard_prediction_views import register_prediction


# ==============================================================================
# PASO 1: Simular dos distritos con decisiones y observaciones distintas
# QUÉ: Devolver una predicción diaria sin artefactos entrenados ni sesión Spark.
# POR QUÉ: La integración debe poder ejecutarse en una copia limpia del repositorio.
# ==============================================================================
def synthetic_prediction(codes, date, with_weather):
    rows = []
    for code in codes:
        rows.extend(day_scenarios(code, date))
    probabilities = {(row['cod_distrito'], row['instante']): .2 if row['cod_distrito'] == 1 else .05
                     for row in rows}
    observed = {(row['cod_distrito'], row['instante']): int(row['cod_distrito'] == 1 and row['hora_del_dia'] == 0)
                for row in rows}
    records = day_comparison(rows, {'calendario': probabilities}, observed, {'calendario': .1})
    records.sort(key=lambda row: (row['instante'], row['distrito']))
    return {'scope': 'dia', 'fecha': date, 'distrito': codes[0], 'distritos': codes,
            'meteorologia_historica': False, 'rows': records}


# ==============================================================================
# PASO 2: Crear un agregado horario temporal de los 21 distritos
# QUÉ: Preparar únicamente datos sintéticos para servir los callbacks reales.
# POR QUÉ: El mapa exige el catálogo completo, aunque solo se predigan dos distritos.
# ==============================================================================
def synthetic_sources(folder):
    rows = []
    for code in range(1, 22):
        for row in day_scenarios(code, '2026-03-15'):
            rows.append({'fecha': '2026-03-15', 'distrito': str(code),
                'instante': pd.Timestamp(row['instante'], unit='s', tz='UTC').isoformat(),
                'dia': 6, 'hora': row['hora_del_dia'],
                'accidentes': int(code == 1 and row['hora_del_dia'] == 0)})
    from dashboard_day_prediction_views import DISTRICTS
    frame = pd.DataFrame(rows)
    frame['distrito'] = frame.distrito.map(DISTRICTS)
    source = folder / 'maps.sqlite'
    with sqlite3.connect(source) as connection:
        frame.to_sql('horas', connection, index=False)
    daily = frame.groupby(['fecha', 'distrito'], as_index=False).agg(
        accidentes=('accidentes', 'sum'), franjas=('accidentes', 'size'))
    daily['positivas'] = daily.accidentes
    daily['medicion'] = 0
    daily.to_csv(folder / 'daily.csv', index=False)
    return source


class DashboardFlowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        source = synthetic_sources(folder)
        self.predictor = Mock(side_effect=synthetic_prediction)
        guard = patch('dashboard_prediction.prediction_resources', side_effect=AssertionError('Spark no debe iniciarse'))
        guard.start()
        self.addCleanup(guard.stop)
        with patch('dashboard.register_maps', side_effect=lambda app: register_maps(app, source=source)), \
             patch('dashboard.register_prediction', side_effect=lambda app: register_prediction(app, day_predictor=self.predictor)), \
             patch('dashboard.register_weather'):
            self.app = create_app(folder / 'daily.csv')
        self.client = self.app.server.test_client()

    def callback(self, output, values, states=None, changed=None):
        key = next(key for key in self.app.callback_map if output in key)
        meta = self.app.callback_map[key]
        outputs = meta['output']
        describe = lambda item: {'id': item.component_id, 'property': item.component_property}
        payload = {'output': key, 'outputs': [describe(item) for item in outputs]
                   if isinstance(outputs, list) else describe(outputs),
                   'inputs': [dict(item, value=values[(item['id'], item['property'])]) for item in meta['inputs']],
                   'state': [dict(item, value=(states or {})[(item['id'], item['property'])]) for item in meta['state']],
                   'changedPropIds': [changed or next(iter(values))[0] + '.' + next(iter(values))[1]]}
        response = self.client.post('/_dash-update-component', json=payload)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[:300])
        return response.get_json()['response']

    def calculate_day(self):
        from dashboard_prediction import LIMITS
        states = {('predict-district', 'value'): 1, ('predict-date', 'date'): '2026-03-15',
                  ('predict-hour', 'value'): 12, ('predict-day-weather', 'value'): [],
                  ('theme', 'value'): 'dark', ('predict-day-districts', 'value'): [1, 2]}
        states.update({('predict-' + name, 'value'): None for name in LIMITS})
        response = self.callback('predict-result.children',
            {('predict-run', 'n_clicks'): 0, ('predict-day-run', 'n_clicks'): 1}, states, 'predict-day-run.n_clicks')
        snapshot = response['predict-computed']['data']
        self.assertEqual(len(snapshot['rows']), 48)
        self.assertFalse(response['predict-show-replay']['disabled'])
        return snapshot

    def history_table(self, data, history, step, progress):
        return self.callback('stream-table.children', {('day-data', 'data'): data,
            ('day-step', 'value'): step, ('predict-history', 'data'): history,
            ('day-reset', 'n_clicks'): 0}, {('replay-history-progress', 'data'): progress}, 'day-step.value')

    def test_prediction_to_replay_keeps_history_and_correct_map(self):
        snapshot = self.calculate_day()
        response = self.callback('predict-history.data', {('predict-computed', 'data'): snapshot},
                                 {('predict-history', 'data'): {}})
        history = response['predict-history']['data']
        link = self.callback('dashboard-tabs.value', {('predict-show-replay', 'n_clicks'): 1},
                             {('predict-computed', 'data'): snapshot})
        self.assertEqual(link['dashboard-tabs']['value'], 'replay')
        date = link['map-date']['date']
        data = self.callback('day-data.data', {('map-date', 'date'): date})['day-data']['data']
        table = self.history_table(data, history, 3, {})
        self.assertIn('6 registros', table['stream-status']['children'])
        self.assertIn('No', str(table['stream-table']['children']))
        progress = table['replay-history-progress']['data']
        self.assertIn('6 registros', self.history_table(data, history, 1, progress)['stream-status']['children'])
        response = self.callback('daily-map-view.children', {('day-data', 'data'): data,
            ('day-step', 'value'): 3, ('theme', 'value'): 'dark', ('day-clock', 'disabled'): True})
        figure = response['daily-map-view']['children']['props']['children']['props']['figure']
        self.assertEqual(sum(figure['data'][0]['z']), 1)
        self.predictor.assert_called_once_with([1, 2], date, False)
