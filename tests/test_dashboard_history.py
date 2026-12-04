"""Regresión del histórico de predicciones, sin el monitor retirado."""
import unittest
from dashboard_history_views import history_layout, register_history, history_view


class DashboardHistoryTests(unittest.TestCase):
    def test_history_has_no_selectors_or_polling_callbacks(self):
        from dash import Dash, html
        app = Dash(__name__)
        app.layout = html.Div(history_layout())
        register_history(app)
        inputs = [item['id'] for callback in app.callback_map.values() for item in callback['inputs']]
        for removed in ['stream-poll', 'stream-start', 'stream-run', 'stream-refresh']:
            self.assertNotIn(removed, inputs)
        self.assertIn('day-step', inputs)
        self.assertTrue(history_view({}, {'date': '2026-03-15'}, 0, {})[0])


if __name__ == "__main__":
    unittest.main()
