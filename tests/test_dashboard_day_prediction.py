"""Predicción diaria: horas físicas, inferencia en lote y contraste sin fuga."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, MagicMock, patch

from dashboard_day_prediction import day_scenarios, day_comparison, add_weather, predict_whole_day
from dashboard_day_prediction_views import computed_day_hour, compute_day_prediction, merge_prediction_history
from dashboard_prediction_views import replay_link


class DayPredictionTests(unittest.TestCase):
    def test_calendar_keeps_dst_physical_hours(self):
        for date, expected in [('2026-03-15', 24), ('2026-03-29', 23), ('2026-10-25', 25)]:
            rows = day_scenarios(1, date)
            self.assertEqual(len(rows), expected)
            self.assertEqual(len({row['instante'] for row in rows}), expected)
            self.assertEqual(len({row['hora'] for row in rows}), expected)
            self.assertTrue(all(b['instante'] - a['instante'] == 3600 for a, b in zip(rows, rows[1:])))
        with self.assertRaises(ValueError):
            day_scenarios(99, '2026-03-15')

    def test_observed_zero_and_missing_do_not_share_an_outcome(self):
        rows = day_scenarios(1, '2026-03-15')
        scores = {'calendario': {row['instante']: .1 for row in rows}}
        result = day_comparison(rows, scores, {rows[0]['instante']: 0}, {'calendario': .1})
        self.assertTrue(result[0]['acierto_calendario'])
        self.assertIsNone(result[1]['acierto_calendario'])
        self.assertEqual(result[0]['decision_calendario'], 0)

    def test_hourly_weather_preserves_zero_and_marks_missing_or_invalid(self):
        rows = day_scenarios(1, '2026-03-15')
        add_weather(rows, {rows[0]['instante']: {'precipitacion': 0, 'temperatura': 15},
                           rows[1]['instante']: {'precipitacion': -1}})
        self.assertEqual(rows[0]['precipitacion'], 0)
        self.assertNotIn('precipitacion', rows[0]['imputadas'])
        self.assertIsNone(rows[1]['precipitacion'])
        self.assertIn('precipitacion', rows[1]['imputadas'])
        self.assertIsNone(rows[2]['temperatura'])

    def test_calendar_batch_never_reads_weather_or_transforms_meteorological_model(self):
        rows = day_scenarios(1, '2026-03-15')
        spark, calendar, meteo = Mock(), Mock(), Mock()
        values = [SimpleNamespace(cod_distrito=1, instante=row['instante'], p=.12) for row in rows]
        calendar.transform.return_value.select.return_value.limit.return_value.collect.return_value = values
        with patch('dashboard_day_prediction.prediction_resources', return_value=(spark, [calendar, meteo])), \
             patch('dashboard_day_prediction.historical_weather') as weather, \
             patch('dashboard_day_prediction.observed_day', return_value={}) as observed, \
             patch('dashboard_day_prediction.saved_thresholds', return_value={'calendario': .1}), \
             patch('pyspark.ml.functions.vector_to_array', return_value=MagicMock()):
            result = predict_whole_day(1, '2026-03-15')
        self.assertEqual(len(result['rows']), 24)
        calendar.transform.assert_called_once()
        meteo.transform.assert_not_called()
        weather.assert_not_called()
        self.assertEqual(observed.call_args.args[:2], (1, '2026-03-15'))
        self.assertTrue(all(row['acierto_calendario'] is None for row in result['rows']))

    def snapshot(self):
        rows = day_scenarios(1, '2026-03-15')
        scores = {'calendario': {row['instante']: .2 for row in rows}}
        result = day_comparison(rows, scores, {rows[0]['instante']: 1}, {'calendario': .1})
        return {'scope': 'dia', 'distrito': 1, 'fecha': '2026-03-15',
                'meteorologia_historica': False, 'rows': result}

    def test_day_result_links_and_follows_replay_hour(self):
        snapshot = self.snapshot()
        content, computed, disabled = compute_day_prediction(1, '2026-03-15', False, 'dark', Mock(return_value=snapshot))
        self.assertFalse(disabled)
        self.assertEqual(len(computed['rows']), 24)
        tab, date, message = replay_link(computed)
        self.assertEqual((tab, date), ('replay', '2026-03-15'))
        self.assertIn('diaria', message)
        data = {'date': date, 'labels': [row['hora'] for row in snapshot['rows']]}
        status, table = computed_day_hour(computed, data, 1)
        self.assertIn('00:00', status)
        self.assertIn('Sí', str(table))
        self.assertIsNone(computed_day_hour(computed, {'date': '2026-03-16'}, 1))
        self.assertIn('Avanza', computed_day_hour(computed, data, 0)[0])

    def test_day_button_ignores_single_hour_fields_and_uses_one_day_request(self):
        from dash import Dash
        from dashboard_prediction_views import prediction_layout, register_prediction
        from dashboard_prediction import LIMITS
        day_predictor = Mock(return_value=self.snapshot())
        hour_predictor = Mock()
        app = Dash(__name__)
        app.layout = prediction_layout()
        register_prediction(app, predictor=hour_predictor, day_predictor=day_predictor)
        key = next(k for k in app.callback_map if 'predict-result.children' in k)
        states = [('predict-district', 'value', 1), ('predict-date', 'date', '2026-03-15'),
                  ('predict-hour', 'value', None), ('predict-day-weather', 'value', []),
                  ('theme', 'value', 'dark'), ('predict-day-districts', 'value', [1])]
        states += [('predict-' + name, 'value', 999) for name in LIMITS]
        response = app.server.test_client().post('/_dash-update-component', json={
            'output': key, 'outputs': [{'id': out.component_id, 'property': out.component_property}
                                     for out in app.callback_map[key]['output']],
            'inputs': [{'id': 'predict-run', 'property': 'n_clicks', 'value': 0},
                       {'id': 'predict-day-run', 'property': 'n_clicks', 'value': 1}],
            'state': [{'id': i, 'property': p, 'value': v} for i, p, v in states],
            'changedPropIds': ['predict-day-run.n_clicks']})
        self.assertEqual(response.status_code, 200)
        day_predictor.assert_called_once_with([1], '2026-03-15', False)
        hour_predictor.assert_not_called()
        self.assertEqual(response.get_json()['response']['predict-computed']['data']['scope'], 'dia')

    def test_multiple_districts_are_scored_in_one_batch_with_distinct_keys(self):
        rows = day_scenarios(1, '2026-03-15') + day_scenarios(2, '2026-03-15')
        spark, model = Mock(), Mock()
        values = [SimpleNamespace(cod_distrito=row['cod_distrito'], instante=row['instante'],
                                  p=.1 * row['cod_distrito']) for row in rows]
        model.transform.return_value.select.return_value.limit.return_value.collect.return_value = values
        first = rows[0]['instante']
        with patch('dashboard_day_prediction.prediction_resources', return_value=(spark, [model, Mock()])),              patch('dashboard_day_prediction.observed_districts', return_value={(1, first): 0, (2, first): 1}),              patch('dashboard_day_prediction.saved_thresholds', return_value={'calendario': .1}),              patch('pyspark.ml.functions.vector_to_array', return_value=MagicMock()):
            snapshot = predict_whole_day([2, 1, 2], '2026-03-15')
        self.assertEqual(snapshot['distritos'], [1, 2])
        self.assertEqual(len(snapshot['rows']), 48)
        self.assertEqual(len({(row['distrito'], row['instante']) for row in snapshot['rows']}), 48)
        self.assertEqual([row['calendario'] for row in snapshot['rows'][:2]], [.1, .2])
        self.assertTrue(all(row['acierto_calendario'] for row in snapshot['rows'][:2]))
        model.transform.assert_called_once()
        with self.assertRaises(ValueError):
            predict_whole_day([], '2026-03-15')

    def test_history_merges_districts_without_duplicates_and_keeps_replayed_hours(self):
        from dashboard_history_views import history_view
        first = self.snapshot()
        second = dict(first, distrito=2, distritos=[2], rows=[dict(row, distrito=2) for row in first['rows']])
        history = merge_prediction_history({}, first)
        history = merge_prediction_history(history, second)
        history = merge_prediction_history(history, second)
        self.assertEqual(len(history['2026-03-15']['rows']), 48)
        data = {'date': '2026-03-15', 'labels': [row['hora'] for row in first['rows']]}
        hidden, status, table, progress = history_view(history, data, 3, {})
        self.assertFalse(hidden)
        self.assertIn('6 registros', status)
        hidden, status, table, progress = history_view(history, data, 1, progress)
        self.assertIn('6 registros', status)  # Retroceder no borra el histórico.
        self.assertIn('Sin evaluar', str(table))
        self.assertEqual(history_view(history, data, 0, progress, reset=True)[3]['2026-03-15'], 0)
        self.assertTrue(history_view(history, {'date': '2026-03-16'}, 1, progress)[0])

    def test_date_change_does_not_import_previous_days_slider_position(self):
        from dash import Dash
        from dashboard_history_views import history_layout, register_history
        app = Dash(__name__)
        app.layout = history_layout()
        register_history(app)
        key = next(iter(app.callback_map))
        history = merge_prediction_history({}, self.snapshot())
        data = {'date': '2026-03-15', 'labels': [row['hora'] for row in self.snapshot()['rows']]}
        response = app.server.test_client().post('/_dash-update-component', json={
            'output': key, 'outputs': [{'id': out.component_id, 'property': out.component_property}
                                     for out in app.callback_map[key]['output']],
            'inputs': [{'id': i, 'property': p, 'value': v} for i, p, v in [
                ('day-data', 'data', data), ('day-step', 'value', 24),
                ('predict-history', 'data', history), ('day-reset', 'n_clicks', 0)]],
            'state': [{'id': 'replay-history-progress', 'property': 'data', 'value': {}}],
            'changedPropIds': ['day-data.data']})
        self.assertEqual(response.status_code, 200)
        result = response.get_json()['response']
        self.assertIn('Avanza', result['stream-status']['children'])
        self.assertIsNone(result['stream-table']['children'])


if __name__ == '__main__':
    unittest.main()
