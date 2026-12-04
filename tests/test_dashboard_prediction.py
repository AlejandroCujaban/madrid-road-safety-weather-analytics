"""Pruebas acotadas del escenario y callback sin entrenar modelos."""
import unittest
from unittest.mock import Mock, patch
from dash import Dash
from dashboard_prediction import scenario_row, LIMITS, observed_hour, compare_outcome
from dashboard_prediction_views import prediction_layout, prediction_result, register_prediction, replay_link


class PredictionTests(unittest.TestCase):
    def test_calendar_and_missing_are_distinct_from_zero(self):
        row = scenario_row(1, '2026-03-15', 12, {'precipitacion': 0})
        self.assertEqual(row['dia_semana'], 7)
        self.assertEqual(row['mes'], 3)
        self.assertEqual(row['precipitacion'], 0)
        self.assertIsNone(row['temperatura'])
        self.assertEqual(set(row), {'cod_distrito', 'hora_del_dia', 'dia_semana', 'mes', *LIMITS})

    def test_invalid_inputs_and_dst_do_not_invoke_predictor(self):
        cases = [(22, '2026-01-01', 12, {}), (1, '2026-01-01', 24, {}),
                 (1, '2026-03-29', 2, {}), (1, '2026-10-25', 2, {}),
                 (1, None, 12, {}), (1, '2026-01-01', 12, {'precipitacion': -1}),
                 (1, '2026-01-01', 12, {'temperatura': float('nan')})]
        predictor = Mock()
        for args in cases:
            with self.assertRaises(ValueError):
                scenario_row(*args)
            result = prediction_result(*args, predictor=predictor)
            self.assertEqual(result.role, 'alert')
        predictor.assert_not_called()

    @patch('dashboard_prediction.saved_thresholds', return_value={'calendario': .1, 'meteorologia': .1})
    def test_callback_calls_predictor_only_for_requested_scenario(self, thresholds):
        predictor = Mock(return_value={'calendario': .1, 'meteorologia': .12,
            'diferencia_pp': 2, 'imputadas': ['humedad_relativa', 'velocidad_viento']})
        app = Dash(__name__)
        app.layout = prediction_layout()
        register_prediction(app, predictor, observer=Mock(return_value={'accidentes': 0, 'label': 0}))
        key = next(k for k in app.callback_map if 'predict-result.children' in k)
        self.assertEqual([item['id'] for item in app.callback_map[key]['inputs']], ['predict-run', 'predict-day-run'])
        states = [('predict-district', 'value', 1), ('predict-date', 'date', '2026-03-15'),
                  ('predict-hour', 'value', 12), ('predict-day-weather', 'value', []), ('theme', 'value', 'dark'), ('predict-day-districts', 'value', [1])]
        states += [('predict-' + name, 'value', value) for name, value in
                   zip(LIMITS, [15, 0, None, None])]
        response = app.server.test_client().post('/_dash-update-component', json={
            'output': key, 'outputs': [{'id': out.component_id, 'property': out.component_property}
                        for out in app.callback_map[key]['output']],
            'inputs': [{'id': 'predict-run', 'property': 'n_clicks', 'value': 1},
                       {'id': 'predict-day-run', 'property': 'n_clicks', 'value': 0}],
            'state': [{'id': i, 'property': p, 'value': v} for i, p, v in states],
            'changedPropIds': ['predict-run.n_clicks']})
        self.assertEqual(response.status_code, 200)
        predictor.assert_called_once_with(1, '2026-03-15', 12,
            dict(zip(LIMITS, [15, 0, None, None])))
        self.assertIn('12.00', response.get_data(as_text=True))

    def test_observation_is_for_target_hour_and_missing_is_not_zero(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        import pandas as pd
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'maps.sqlite'
            data = pd.DataFrame({'fecha': ['2026-03-15'] * 2, 'distrito': ['Centro'] * 2,
                                 'dia': [6, 6], 'hora': [11, 12], 'accidentes': [4, 0]})
            with sqlite3.connect(source) as connection:
                data.to_sql('horas', connection, index=False)
            self.assertEqual(observed_hour(1, '2026-03-15', 11, source)['accidentes'], 4)
            self.assertEqual(observed_hour(1, '2026-03-15', 12, source), {'accidentes': 0, 'label': 0})
            self.assertIsNone(observed_hour(1, '2026-03-15', 13, source))
            self.assertIsNone(observed_hour(2, '2026-03-15', 12, source))

    @patch('dashboard_prediction.saved_thresholds', return_value={'calendario': .1, 'meteorologia': .1})
    def test_decisions_use_saved_threshold_strictly_and_not_daily_total(self, thresholds):
        result = {'calendario': .1, 'meteorologia': .12}
        rows = compare_outcome(result, {'accidentes': 0, 'label': 0})
        self.assertTrue(rows[0]['acierto'])
        self.assertFalse(rows[1]['acierto'])
        self.assertEqual(compare_outcome(result, None), [])

    def test_link_uses_computed_scenario(self):
        tab, date, message = replay_link({'distrito': 1, 'fecha': '2026-03-15', 'hora': 12})
        self.assertEqual((tab, date), ('replay', '2026-03-15'))
        self.assertIn('Centro', message)
        self.assertIn('12:00', message)


if __name__ == '__main__':
    unittest.main()
