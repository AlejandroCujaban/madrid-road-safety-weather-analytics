"""Pruebas de consultas geográficas, acumulación y controles históricos."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
import pandas as pd
from dashboard_geography import query_counts, prepare_replay, replay_day
from dashboard_maps import load_geometry, district_map, daily_snapshot
from dashboard_maps import register_maps
from dash import Dash, html

class MapTests(unittest.TestCase):
    def setUp(self):
        self.geometry = load_geometry()
        self.names = [f['properties']['NOMBRE'] for f in self.geometry['features']]

    def day_counts(self, start, end):
        hours = pd.date_range(start, end, tz='Europe/Madrid', freq='h', inclusive='left')
        return pd.DataFrame([{'instante': time.tz_convert('UTC').isoformat(),
            'distrito': name, 'accidentes': 1} for time in hours for name in self.names])

    def test_dst_accumulation_and_controls(self):
        for start, end, hours in [('2025-03-30', '2025-03-31', 23),
                                  ('2025-10-26', '2025-10-27', 25)]:
            counts = self.day_counts(start, end)
            data = prepare_replay(counts, self.names)
            figure, status = daily_snapshot(self.geometry, data, hours, 'dark')
            self.assertEqual(len(data['labels']), hours)
            self.assertEqual(sum(figure.data[0].z), 21 * hours)
            self.assertEqual(len(set(data['labels'])), hours)
            self.assertEqual(figure.data[0].zmax, hours)
            self.assertIn('Finalizado', status)
            first, _ = daily_snapshot(self.geometry, data, 1, 'light')
            self.assertEqual(sum(first.data[0].z), 21)
            self.assertNotEqual(first.data[0].uid, figure.data[0].uid)
            self.assertNotEqual(first.layout.datarevision, figure.layout.datarevision)
            self.assertEqual(first.data[0].zmax, figure.data[0].zmax)

    def test_empty_selection_removes_previous_layer_and_stays_white(self):
        from dashboard_maps import refreshed_map
        selected = district_map(self.geometry, pd.DataFrame({'distrito': ['Centro'], 'accidentes': [5]}), 'dark')
        empty = district_map(self.geometry, pd.DataFrame(columns=['distrito', 'accidentes']), 'dark')
        self.assertNotEqual(refreshed_map(selected, 'concentration').key,
                            refreshed_map(empty, 'concentration').key)
        self.assertTrue(all(pd.isna(value) for value in empty.data[0].z))
        self.assertFalse(empty.data[0].showscale)
        self.assertEqual(empty.layout.map.layers[0].color, '#FFFFFF')
        self.assertEqual(selected.data[0].colorscale[0][1], '#FFFFFF')

    def test_replay_fill_changes_with_accumulated_counts(self):
        counts = self.day_counts('2025-01-01', '2025-01-02')
        data = prepare_replay(counts, self.names)
        figures = [daily_snapshot(self.geometry, data, step, 'dark')[0] for step in [0, 1, 24]]
        fills = [figure.layout.map.layers[0].color for figure in figures]
        self.assertEqual(fills[0], '#FFFFFF')
        self.assertNotEqual(fills[0], fills[1])
        self.assertNotEqual(fills[1], fills[2])
        self.assertEqual(len(figures[2].layout.map.layers), 22)
        self.assertEqual(figures[0].layout.margin, figures[2].layout.margin)
        self.assertFalse(figures[2].layout.margin.autoexpand)
        self.assertEqual(figures[0].layout.map.domain, figures[2].layout.map.domain)
        from dashboard_maps import refreshed_map
        keys = [refreshed_map(figure, 'daily-map').key for figure in figures]
        self.assertEqual(len(set(keys)), 3)
        self.assertEqual(refreshed_map(figures[0], 'daily-map').key, keys[0])

    def test_missing_cells_rejected(self):
        counts = self.day_counts('2025-03-30', '2025-03-31').iloc[1:]
        with self.assertRaisesRegex(ValueError, 'ausentes'):
            prepare_replay(counts, self.names)
        with self.assertRaisesRegex(ValueError, 'ausentes'):
            prepare_replay(counts.iloc[20:], self.names)

    def test_query_filters_and_zero(self):
        counts = pd.DataFrame({'fecha': ['2025-01-01'] * 3,
            'instante': ['2025-01-01T00:00:00Z'] * 3,
            'distrito': ['Centro', 'Centro', 'Retiro'], 'dia': [2, 2, 2],
            'hora': [0, 1, 0], 'accidentes': [0, 3, 5]})
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'maps.sqlite'
            with sqlite3.connect(source) as connection:
                counts.to_sql('horas', connection, index=False)
            result = query_counts(source, '2025-01-01', '2025-01-01', ['Centro'], [2], [0])
            self.assertEqual(result.accidentes.tolist(), [0])
            figure = district_map(self.geometry, result, 'dark')
            self.assertEqual(figure.data[0].z[0], 0)
            self.assertTrue(pd.isna(figure.data[0].z[1]))
            self.assertTrue(query_counts(source, '2025-01-01', '2025-01-01', ['Centro'], [], [0]).empty)

    def test_concentration_callback_updates_values_and_status(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'maps.sqlite'
            counts = pd.DataFrame({'fecha': ['2025-01-01'] * 2, 'distrito': ['Centro'] * 2,
                'dia': [2, 2], 'hora': [0, 1], 'accidentes': [2, 7]})
            with sqlite3.connect(source) as connection:
                counts.to_sql('horas', connection, index=False)
            app = Dash(__name__, suppress_callback_exceptions=True)
            app.layout = html.Div()
            register_maps(app, source=source)
            key = next(k for k in app.callback_map if 'concentration-view.children' in k)
            client = app.server.test_client()
            for hours, total in [([0, 23], 9), ([0, 0], 2)]:
                inputs = [('dates', 'start_date', '2025-01-01'), ('dates', 'end_date', '2025-01-01'),
                    ('districts', 'value', ['Centro']), ('map-days', 'value', [2]),
                    ('map-hours', 'value', hours), ('theme', 'value', 'dark')]
                response = client.post('/_dash-update-component', json={'output': key,
                    'outputs': [{'id': 'concentration-view', 'property': 'children'},
                                {'id': 'map-selection', 'property': 'children'}],
                    'inputs': [{'id': i, 'property': p, 'value': v} for i, p, v in inputs],
                    'state': [], 'changedPropIds': ['map-hours.value']})
                self.assertEqual(response.status_code, 200)
                result = response.get_json()['response']
                self.assertEqual(result['concentration-view']['children']['props']['children']['props']['figure']['data'][0]['z'][0], total)
                self.assertTrue(result['map-selection']['children'].startswith(f'{total} accidentes'))

    def callback_request(self, app, key, inputs, state=(), changed=None):
        outputs = app.callback_map[key]['output']
        if isinstance(outputs, list):
            outputs = [{'id': o.component_id, 'property': o.component_property} for o in outputs]
        else:
            outputs = {'id': outputs.component_id, 'property': outputs.component_property}
        payload = {'output': key, 'outputs': outputs,
            'inputs': [{'id': i, 'property': p, 'value': v} for i, p, v in inputs],
            'state': [{'id': i, 'property': p, 'value': v} for i, p, v in state],
            'changedPropIds': [changed or f'{inputs[0][0]}.{inputs[0][1]}']}
        with app.server.test_client() as client:
            response = client.post('/_dash-update-component', json=payload)
        self.assertEqual(response.status_code, 200)
        return response.get_json()['response']

    def exercise_controls(self, app, data):
        key = next(k for k in app.callback_map if 'day-step.value' in k)
        step, paused = 0, True
        actions = [('day-data', 0, True), ('day-play', 0, False),
                   ('day-clock', 1, False), ('day-pause', 1, True),
                   ('day-clock', 1, True), ('day-play', 1, False),
                   ('day-reset', 0, True)]
        for action, expected, stopped in actions:
            inputs = [('day-data', 'data', data), ('day-play', 'n_clicks', 1),
                ('day-pause', 'n_clicks', 1), ('day-reset', 'n_clicks', 1),
                ('day-clock', 'n_intervals', 1)]
            state = [('day-step', 'value', step), ('day-clock', 'disabled', paused)]
            prop = 'data' if action == 'day-data' else ('n_intervals' if action == 'day-clock' else 'n_clicks')
            result = self.callback_request(app, key, inputs, state, f'{action}.{prop}')
            step, paused = result['day-step']['value'], result['day-clock']['disabled']
            self.assertEqual((step, paused), (expected, stopped))
            self.assertEqual(result['day-step']['max'], len(data['labels']))
        state = [('day-step', 'value', len(data['labels']) - 1), ('day-clock', 'disabled', False)]
        result = self.callback_request(app, key, inputs, state, 'day-clock.n_intervals')
        self.assertEqual(result['day-step']['value'], len(data['labels']))
        self.assertTrue(result['day-clock']['disabled'])
        state = [('day-step', 'value', len(data['labels'])), ('day-clock', 'disabled', False)]
        result = self.callback_request(app, key, inputs, state, 'day-data.data')
        self.assertEqual(result['day-step']['value'], 0)
        self.assertTrue(result['day-clock']['disabled'])

    def test_unavailable_day_is_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            data = replay_day(Path(folder) / 'missing.sqlite', '2025-01-01', self.names)
            self.assertEqual(data['labels'], [])
            figure, status = daily_snapshot(self.geometry, data, 0, 'dark')
            self.assertIn('No se pueden leer', status)
            self.assertTrue(figure.layout.annotations)

    def test_replay_callbacks_and_visible_total(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'maps.sqlite'
            counts = self.day_counts('2025-10-26', '2025-10-27')
            dates = pd.to_datetime(counts.instante, utc=True).dt.tz_convert('Europe/Madrid')
            rows = counts.assign(fecha=dates.dt.strftime('%Y-%m-%d'), dia=dates.dt.dayofweek, hora=dates.dt.hour)
            with sqlite3.connect(source) as connection:
                rows.to_sql('horas', connection, index=False)
            app = Dash(__name__, suppress_callback_exceptions=True)
            app.layout = html.Div()
            register_maps(app, source=source)
            result = self.callback_request(app, 'day-data.data', [('map-date', 'date', '2025-10-26')])
            data = result['day-data']['data']
            self.exercise_controls(app, data)
            key = next(k for k in app.callback_map if 'daily-map-view.children' in k)
            for step, total in [(0, 0), (1, 21), (25, 525)]:
                inputs = [('day-data', 'data', data), ('day-step', 'value', step),
                          ('theme', 'value', 'dark'), ('day-clock', 'disabled', True)]
                result = self.callback_request(app, key, inputs)
                self.assertEqual(sum(result['daily-map-view']['children']['props']['children']['props']['figure']['data'][0]['z']), total)
                self.assertIn(f'{total} acumulados', result['day-status']['children'])

if __name__ == '__main__':
    unittest.main()
