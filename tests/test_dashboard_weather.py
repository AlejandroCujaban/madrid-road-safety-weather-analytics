"""Calidad de origen, lluvia y callbacks sobre agregados meteorológicos."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from dash import Dash, html
from dashboard_weather import STATES, quality_block, rain_block, rain_summary, station_catalog
from dashboard_weather_views import quality_data, quality_figures, availability_view, rain_view, register_weather
from eda_ayuntamiento import WEATHER

def plotly_values(value):
    if isinstance(value, dict):
        import base64
        return np.frombuffer(base64.b64decode(value['bdata']), dtype=value['dtype'])
    return value


class WeatherDashboardTests(unittest.TestCase):
    def test_dashboard_catalog_contains_only_initial_21_stations(self):
        catalog = station_catalog()
        self.assertEqual(len(catalog), 21)
        self.assertEqual(catalog.estacion.nunique(), 21)
        self.assertEqual(catalog.estacion.iloc[-1], 110)
        self.assertFalse(catalog.estacion.isin([111, 112, 113, 114, 115]).any())

    def raw_quality(self):
        block = pd.DataFrame({'ESTACION': ['1'], 'MAGNITUD': ['89'],
                              'ANO': ['2025'], 'MES': ['1'], 'DIA': ['1']})
        for hour in range(1, 25):
            block[f'H{hour:02}'] = '1'
            block[f'V{hour:02}'] = 'V'
        for hour, value in enumerate(['', 'inf', 'texto', '-1', '0', '0'], 1):
            block[f'H{hour:02}'] = value
        block['V05'] = 'N'
        return block

    def rain_fixture(self):
        block = pd.DataFrame({'fecha_hora': pd.date_range('2025-01-01', periods=5, freq='h', tz='Europe/Madrid').astype(str),
            'distrito': 'Centro', 'anio': 2025, 'mes': 1, 'dia_semana': 2, 'hora_del_dia': range(5),
            'num_accidentes': [0, 2, 1, 1, 0], 'label': [0, 1, 1, 1, 0]})
        for name in WEATHER:
            block[name] = np.nan
        block['precipitacion'] = [0, 1, np.nan, -1, 301]
        return rain_block(block, set())

    def test_quality_states_are_exclusive_and_zero_valid(self):
        result = quality_block(self.raw_quality())
        self.assertEqual(result.total.sum(), 24)
        self.assertEqual(result[STATES].sum(axis=1).tolist(), [24])
        self.assertEqual(result.validas.tolist(), [19])
        for state in STATES[1:]:
            self.assertEqual(result[state].tolist(), [1])
        block = pd.concat([self.raw_quality(), self.raw_quality()], ignore_index=True)
        block.index = [4, 9]
        self.assertEqual(quality_block(block).total.sum(), 48)

    def test_catalog_barajas_and_arganzuela_selection(self):
        catalog = station_catalog()
        barajas = catalog.loc[catalog.distrito.eq('Barajas')]
        self.assertIn('Juan Carlos I', barajas.nombre.tolist())
        self.assertTrue(catalog.loc[catalog.distrito.eq('Arganzuela')].empty)

    def test_rain_preserves_denominators_and_invalid_values(self):
        grouped = self.rain_fixture()
        summary = rain_summary(grouped, '2025-01-01', '2025-01-01', ['Centro']).set_index('estado')
        self.assertEqual(summary.franjas.sum(), 5)
        self.assertEqual(summary.accidentes.sum(), 4)
        self.assertEqual(summary.loc['Valor inválido', 'franjas'], 2)
        self.assertEqual(summary.loc['0 mm', 'proporcion'], 0)
        self.assertEqual(summary.loc['Sin medición', 'franjas'], 1)
        empty = rain_summary(grouped, '2025-01-01', '2025-01-01', [])
        self.assertTrue(empty.proporcion.isna().all())

    def test_quality_missing_station_variable_remains_unrated(self):
        quality = quality_block(self.raw_quality())
        catalog = pd.DataFrame({'estacion': [1, 2], 'nombre': ['Uno', 'Dos'],
            'distrito': ['Centro', 'Centro'], 'longitude': [-3.7, -3.69], 'latitude': [40.4, 40.41]})
        grouped, stations = quality_data(quality, catalog, '2025-01-01', '2025-01-01', ['Centro'])
        for theme in ['dark', 'light']:
            map_fig, ranking, values = quality_figures(grouped, stations, 'precipitacion', theme)
            self.assertEqual(len(map_fig.data[1].lat), 1)
            self.assertEqual(len(map_fig.data[0].lat), 1)
            grey_codes = {int(row[0]) for row in map_fig.data[0].customdata}
            measured_codes = {int(row[2]) for row in map_fig.data[1].customdata}
            self.assertFalse(grey_codes & measured_codes)
            self.assertEqual(grey_codes | measured_codes, {1, 2})
            figure, status = availability_view(grouped, stations, 'precipitacion', [1, 2], theme)
            self.assertTrue(pd.isna(figure.data[0].x[0]))
            self.assertIn('Sin registros: Dos', status)
            self.assertEqual(values.total.sum(), 24)
        grouped, stations = quality_data(quality, catalog, '2025-01-01', '2025-01-01', [])
        self.assertTrue(grouped.empty)
        self.assertEqual(len(quality_figures(grouped, stations, 'precipitacion', 'dark')[2]), 0)
        empty_map = quality_figures(grouped, stations, 'precipitacion', 'dark')[0]
        self.assertEqual(len(empty_map.data), 0)
        self.assertIn('Sin datos', empty_map.layout.annotations[0].text)

    def callback_request(self, app, key, inputs, state=()):
        outputs = app.callback_map[key]['output']
        payload = {'output': key, 'outputs': [{'id': o.component_id, 'property': o.component_property} for o in outputs],
            'inputs': [{'id': i, 'property': p, 'value': v} for i, p, v in inputs], 'state': [{'id': i, 'property': p, 'value': v} for i, p, v in state],
            'changedPropIds': ['districts.value']}
        with app.server.test_client() as client:
            response = client.post('/_dash-update-component', json=payload)
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.get_json()['response']

    def weather_app(self):
        catalog = pd.DataFrame({'estacion': [1], 'nombre': ['Uno'], 'distrito': ['Centro'],
                               'longitude': [-3.7], 'latitude': [40.4]})
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            quality = quality_block(self.raw_quality())
            temperature = quality.copy()
            temperature['variable'] = 'temperatura'
            temperature['validas'] = 24
            temperature[STATES[1:]] = 0
            pd.concat([quality, temperature]).to_csv(output / 'calidad_estaciones.csv', index=False)
            self.rain_fixture().to_csv(output / 'lluvia_diaria.csv', index=False)
            app = Dash(__name__, suppress_callback_exceptions=True)
            app.layout = html.Div()
            with patch('dashboard_weather_views.station_catalog', return_value=catalog):
                register_weather(app, output)
        return app

    def test_weather_callbacks_with_synthetic_aggregates(self):
        app = self.weather_app()
        common = [('dates', 'start_date', '2025-01-01'), ('dates', 'end_date', '2025-01-01'),
                  ('districts', 'value', ['Centro'])]
        key = next(k for k in app.callback_map if 'station-quality-view.children' in k)
        result = self.callback_request(app, key, common + [('quality-variable', 'value', 'precipitacion'), ('theme', 'value', 'dark')])
        self.assertIn('24 casillas', result['quality-status']['children'])
        key = next(k for k in app.callback_map if 'rain-comparison.figure' in k)
        result = self.callback_request(app, key, common + [('theme', 'value', 'dark')])
        values = result['rain-comparison']['figure']['data'][0]['y']
        self.assertEqual(values[:3], [100.0, 0.0, 100.0])

    def test_timeline_weights_publications_and_preserves_gaps(self):
        from dashboard_weather import quality_timeline
        from dashboard_weather_views import incidence_figure
        quality = quality_block(self.raw_quality())
        extra = quality.copy()
        extra['estacion'] = 2
        extra['total'] = 48
        extra[STATES] = 0
        extra['validas'] = 48
        march = quality.copy()
        march['fecha'] = '2025-03-01'
        catalog = pd.DataFrame({'estacion': [1, 2, 3], 'distrito': ['Centro'] * 3})
        source = pd.concat([quality, extra, march], ignore_index=True)
        series = quality_timeline(source, catalog, '2025-01-01', '2025-03-31',
                                  ['Centro'], 'precipitacion', 'mensual')
        self.assertEqual(series.total.sum(), 96)
        self.assertAlmostEqual(series.ausentes_pct.iloc[0], 100 / 72)
        self.assertTrue(pd.isna(series.ausentes_pct.iloc[1]))
        figure, _ = incidence_figure(series, 'dark')
        self.assertFalse(figure.data[0].connectgaps)
        for frequency in ['semanal', 'anual']:
            grouped = quality_timeline(source, catalog, '2025-01-01', '2025-03-31',
                                       ['Centro'], 'precipitacion', frequency)
            self.assertEqual(grouped.total.sum(), 96)
        for start, end, districts in [('2025-03-31', '2025-01-01', ['Centro']),
                                       ('2025-01-01', '2025-03-31', [])]:
            empty = quality_timeline(source, catalog, start, end, districts, 'precipitacion', 'mensual')
            self.assertTrue(empty.empty)
            self.assertIn('Sin datos', incidence_figure(empty, 'light')[1])

    def test_timeline_callback_filters_variable_and_district(self):
        app = self.weather_app()
        key = next(k for k in app.callback_map if 'quality-timeline.figure' in k)
        for variable, districts, total in [('precipitacion', ['Centro'], 24),
                                            ('temperatura', ['Centro'], 24),
                                            ('precipitacion', ['Retiro'], 0)]:
            result = self.callback_request(app, key, [
                ('dates', 'start_date', '2025-01-01'), ('dates', 'end_date', '2025-01-01'),
                ('districts', 'value', districts), ('quality-variable', 'value', variable),
                ('quality-frequency', 'value', 'mensual'), ('theme', 'value', 'dark')])
            if total:
                self.assertIn('24 casillas', result['quality-timeline-status']['children'])
                expected = 100 / 24 if variable == 'precipitacion' else 0
                self.assertAlmostEqual(result['quality-timeline']['figure']['data'][0]['y'][0], expected)
            else:
                self.assertIn('Sin datos', result['quality-timeline-status']['children'])

    def test_station_map_replaces_points_when_variable_or_district_changes(self):
        app = self.weather_app()
        key = next(k for k in app.callback_map if 'station-quality-view.children' in k)
        selections = [('precipitacion', ['Centro']), ('temperatura', ['Centro']),
                      ('temperatura', []), ('temperatura', ['Centro'])]
        keys = []
        for variable, districts in selections:
            result = self.callback_request(app, key, [
                ('dates', 'start_date', '2025-01-01'), ('dates', 'end_date', '2025-01-01'),
                ('districts', 'value', districts), ('quality-variable', 'value', variable),
                ('theme', 'value', 'dark')])
            wrapper = result['station-quality-view']['children']['props']
            figure = wrapper['children']['props']['figure']
            keys.append(wrapper.get('key'))
            if not districts:
                self.assertEqual(figure['data'], [])
                self.assertIn('Sin datos', figure['layout']['annotations'][0]['text'])
                continue
            grey, measured = figure['data']
            self.assertEqual(len(plotly_values(grey['lat'])), 0)
            self.assertIn(WEATHER[variable], measured['hovertemplate'])
            expected = 100.0 if variable == 'temperatura' else 100 * 19 / 24
            self.assertAlmostEqual(plotly_values(measured['marker']['color'])[0], expected)
            self.assertIn('24 casillas', result['quality-status']['children'])
        self.assertNotEqual(keys[0], keys[1])
        self.assertNotEqual(keys[1], keys[2])
        self.assertEqual(keys[1], keys[3])

    def test_availability_filters_update_chart(self):
        app = self.weather_app()
        key = next(k for k in app.callback_map if 'quality-availability.figure' in k)
        common = [('dates', 'start_date', '2025-01-01'), ('dates', 'end_date', '2025-01-01'),
                  ('districts', 'value', ['Centro'])]
        for variable, selected, expected in [('precipitacion', [1], [100 * 19 / 24]),
                                             ('temperatura', [1], [100.0]),
                                             ('temperatura', [], [])]:
            result = self.callback_request(app, key, common + [('availability-variable', 'value', variable),
                ('availability-stations', 'value', selected), ('theme', 'value', 'dark')])
            values = result['quality-availability']['figure']['data'][0]['x']
            self.assertEqual(values, expected)
            self.assertEqual(result['quality-availability']['style']['--graph-height'], '350px')
        key = next(k for k in app.callback_map if 'availability-stations.options' in k)
        result = self.callback_request(app, key, [('districts', 'value', ['Centro'])],
                                       [('availability-stations', 'value', None)])
        self.assertEqual(result['availability-stations']['value'], [1])
        result = self.callback_request(app, key, [('districts', 'value', ['Retiro'])],
                                       [('availability-stations', 'value', [1])])
        self.assertEqual(result['availability-stations']['options'], [])
        self.assertEqual(result['availability-stations']['value'], [])

if __name__ == '__main__':
    unittest.main()
