"""Comprobaciones sintéticas de filtros, denominadores y calendario de Dash."""
import tempfile
import unittest
from pathlib import Path
import os
import subprocess
import sys

import pandas as pd

from dashboard import create_app, render_selection, page_layout
from dashboard_data import daily_block, select_daily, time_series
from eda_ayuntamiento import WEATHER


def layout_components(component):
    yield component
    children = getattr(component, 'children', [])
    if not isinstance(children, (list, tuple)):
        children = [children]
    for child in children:
        if hasattr(child, 'to_plotly_json'):
            yield from layout_components(child)


class DashboardTests(unittest.TestCase):
    def test_direct_entry_without_pythonpath(self):
        script = Path(__file__).resolve().parents[1] / "src/frontend/dashboard.py"
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, str(script), "--help"],
                cwd=folder, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--puerto", result.stdout)

    def setUp(self):
        self.daily = pd.DataFrame({
            "fecha": ["2025-01-01", "2025-01-02", "2025-01-01"],
            "distrito": ["Centro", "Centro", "Retiro"],
            "franjas": [24, 24, 24], "accidentes": [2, 1, 0],
            "positivas": [1, 1, 0], "medicion": [12, 0, 0]})

    def test_thematic_panels_keep_graphs_and_filters_mounted(self):
        components = list(layout_components(page_layout(self.daily)))
        ids = [node.id for node in components if getattr(node, 'id', None)]
        self.assertEqual(len(ids), len(set(ids)))
        by_id = {node.id: node for node in components if getattr(node, 'id', None)}
        tabs = by_id['dashboard-tabs']
        self.assertEqual([tab.value for tab in tabs.children],
                         ['overview', 'geography', 'replay', 'quality', 'rain', 'prediction', 'assistant'])
        self.assertFalse(getattr(by_id['panel-overview'], 'hidden', False))
        for panel in ['geography', 'replay', 'quality', 'rain', 'prediction', 'assistant']:
            self.assertTrue(by_id[f'panel-{panel}'].hidden)
        for key in ['dates', 'districts', 'theme', 'frequency', 'evolution', 'concentration', 'daily-map']:
            self.assertIn(key, by_id)

    def test_context_filters_and_notes_follow_active_view(self):
        from dashboard import filter_visibility, page_notes
        from dashboard_weather_views import quality_notes
        for tab in ['overview', 'geography', 'quality', 'rain', 'replay']:
            self.assertEqual(filter_visibility(tab), (tab in ('replay', 'prediction', 'streaming'), tab != 'overview'))
        notes = {tab: str(page_notes(self.daily, tab).to_plotly_json())
                 for tab in ['overview', 'geography', 'rain', 'replay']}
        self.assertIn('resumen diario', notes['overview'])
        self.assertIn('sin ajustar por población', notes['geography'])
        self.assertIn('contraste complementario usa salidas publicadas', notes['replay'])
        self.assertIn('retrospectiva', notes['rain'])
        for view in ['map', 'availability', 'incidents']:
            text = str(quality_notes(view).to_plotly_json())
            self.assertIn('H01–H24', text)
            self.assertNotIn('2019–2024', text)
        self.assertIn('Cada barra', str(quality_notes('availability')))
        self.assertIn('Ranking', str(quality_notes('incidents')))

    def test_navigation_callback_hides_irrelevant_filters(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'daily.csv'
            self.daily.to_csv(source, index=False)
            app = create_app(source)
            key = next(k for k in app.callback_map if 'view-filters.hidden' in k)
            for tab in ['overview', 'geography', 'replay', 'quality', 'rain', 'prediction', 'assistant']:
                response = app.server.test_client().post('/_dash-update-component', json={
                    'output': key, 'outputs': [
                        {'id': 'view-filters', 'property': 'hidden'},
                        {'id': 'frequency-control', 'property': 'hidden'}],
                    'inputs': [{'id': 'dashboard-tabs', 'property': 'value', 'value': tab}],
                    'state': [], 'changedPropIds': ['dashboard-tabs.value']})
                self.assertEqual(response.status_code, 200)
                result = response.get_json()['response']
                self.assertEqual(result['view-filters']['hidden'], tab in ('replay', 'prediction', 'assistant'))
                self.assertEqual(result['frequency-control']['hidden'], tab != 'overview')

    def test_filters_and_series_conserve_totals(self):
        selected = select_daily(self.daily, "2025-01-01", "2025-01-01", ["Centro"])
        self.assertEqual(selected.accidentes.sum(), 2)
        self.assertEqual(selected.positivas.sum(), 1)
        for frequency in ["semanal", "mensual", "anual"]:
            series = time_series(self.daily, frequency)
            self.assertEqual(series.accidentes.sum(), 3)
            self.assertEqual(series.franjas.sum(), 72)

    def test_select_and_clear_all_districts(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'daily.csv'
            self.daily.to_csv(source, index=False)
            app = create_app(source)
            for dropdown in ('districts', 'predict-day-districts'):
                with self.subTest(dropdown=dropdown), app.server.test_client() as client:
                    options = next(component.options for component in layout_components(app.layout)
                                   if getattr(component, 'id', None) == dropdown)
                    buttons = [f'{dropdown}-select-all', f'{dropdown}-clear-all']
                    all_districts = ['Centro', 'Retiro'] if dropdown == 'districts' else list(range(1, 22))
                    for button, expected in zip(buttons, [all_districts, []]):
                        response = client.post('/_dash-update-component', json={
                            'output': f'{dropdown}.value',
                            'outputs': {'id': dropdown, 'property': 'value'},
                            'inputs': [{'id': item, 'property': 'n_clicks', 'value': int(item == button)}
                                       for item in buttons],
                            'state': [{'id': dropdown, 'property': 'options', 'value': options}],
                            'changedPropIds': [f'{button}.n_clicks'],
                        })
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.get_json()['response'][dropdown]['value'], expected)

    def test_empty_and_reversed_selection(self):
        for start, end, districts in [("2025-01-01", "2025-01-02", []),
                                      ("2025-02-01", "2025-01-01", ["Centro"])]:
            cards, figure, status = render_selection(self.daily, start, end, districts, "mensual")
            self.assertIn("Sin datos", status)
            self.assertEqual(len(figure.data), 0)
            self.assertEqual(cards[2].children[1].children, "—")

    def test_dst_and_duplicates_across_blocks(self):
        for start, end, hours in [("2025-03-30", "2025-03-31", 23),
                                  ("2025-10-26", "2025-10-27", 25)]:
            dates = pd.date_range(start, end, tz="Europe/Madrid", freq="h", inclusive="left")
            block = pd.DataFrame({"fecha_hora": dates.astype(str), "distrito": "Centro",
                "num_accidentes": 0, "label": 0, "anio": 2025, "mes": dates.month,
                "dia_semana": dates.dayofweek, "hora_del_dia": dates.hour})
            for name in WEATHER:
                block[name] = float("nan")
            seen = set()
            summary = daily_block(block, seen)
            self.assertEqual(summary.franjas.sum(), hours)
            self.assertEqual(summary.medicion.sum(), 0)
            with self.assertRaisesRegex(ValueError, "duplicadas"):
                daily_block(block.iloc[:1], seen)

    def test_app_serves_layout_and_callback(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "daily.csv"
            self.daily.to_csv(source, index=False)
            app = create_app(source)
            client = app.server.test_client()
            for path in ["/", "/_dash-layout", "/_dash-dependencies", "/assets/dashboard.css"]:
                with client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
            key = next(iter(app.callback_map))
            inputs = [("dates", "start_date", "2025-01-01"),
                      ("dates", "end_date", "2025-01-02"),
                      ("districts", "value", ["Centro"]), ("frequency", "value", "mensual"),
                      ("theme", "value", "dark")]
            response = client.post("/_dash-update-component", json={"output": key,
                "outputs": [{"id": i, "property": p} for i, p in
                            [("metrics", "children"), ("evolution", "figure"), ("selection", "children")]],
                "inputs": [{"id": i, "property": p, "value": v} for i, p, v in inputs],
                "state": [], "changedPropIds": ["districts.value"]})
            self.assertEqual(response.status_code, 200)
            figure = response.get_json()["response"]["evolution"]["figure"]
            self.assertEqual(figure["data"][0]["y"][0], 3)
            self.assertEqual(figure["layout"]["paper_bgcolor"], "#171B30")

    def test_duckdb_summary_sees_new_values_without_restarting(self):
        from contextlib import closing
        from unittest.mock import patch
        import duckdb
        from dashboard_database import daily_summary
        from src.sql_safety import conectar

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'madrid.duckdb'
            weather = ', '.join(f'NULL::DOUBLE AS {column}' for column in WEATHER)
            with closing(duckdb.connect(str(path))) as writer:
                writer.execute(f"""
                    CREATE TABLE panel_distrito_hora AS
                    SELECT TIMESTAMPTZ '2025-01-01 05:00:00+01' AS fecha_hora,
                           'Centro' AS distrito, 1::BIGINT AS num_accidentes, 1 AS label, {weather}
                """)
            with patch('src.sql_safety.DATABASE', path):
                initial = daily_summary().iloc[0]
                self.assertEqual((initial.accidentes, initial.medicion), (1, 0))
                with closing(duckdb.connect(str(path))) as writer:
                    writer.execute("UPDATE panel_distrito_hora SET num_accidentes = 3")
                with closing(conectar()) as reader:
                    total = reader.sql("SELECT sum(num_accidentes) FROM panel_distrito_hora").fetchone()[0]
                self.assertEqual(daily_summary().iloc[0].accidentes, total)
                self.assertEqual(total, 3)

    def test_theme_preserves_data(self):
        figures = [render_selection(self.daily, "2025-01-01", "2025-01-02",
                   ["Centro"], "mensual", theme)[1] for theme in ["dark", "light"]]
        self.assertEqual(list(figures[0].data[0].y), list(figures[1].data[0].y))
        self.assertNotEqual(figures[0].layout.paper_bgcolor, figures[1].layout.paper_bgcolor)


if __name__ == "__main__":
    unittest.main()
