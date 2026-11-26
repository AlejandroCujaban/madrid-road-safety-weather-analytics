"""Comprueba los denominadores y códigos especiales del resumen meteorológico."""
import unittest

import pandas as pd

from eda_datasets import rain_counts, sun_counts, inventory_chart, inventory_html, datasets


class DatasetSummaryTest(unittest.TestCase):
    def test_original_rain_codes(self):
        data = pd.DataFrame({'prec': ['1,2', '0', 'Ip', 'Acum', None, '-1', 'inf', '']})
        result = rain_counts(data, 'prec')
        self.assertEqual(result, dict(lluvia=2, sin_lluvia=1, lluvia_sin_identificar=5, trazas=1))
        self.assertEqual(result['lluvia'] + result['sin_lluvia'] + result['lluvia_sin_identificar'], len(data))

    def test_aggregated_trace_and_accumulation(self):
        data = pd.DataFrame({'prec': [0., None, 0., 2.], 'ip': [1, 0, 0, 0], 'acum': [0, 1, 1, 0]})
        self.assertEqual(rain_counts(data, 'prec', 'ip', 'acum'),
                         dict(lluvia=2, sin_lluvia=0, lluvia_sin_identificar=2, trazas=1))

    def test_solar_measurement_and_unknown(self):
        data = pd.DataFrame({'sol': ['8,4', '0', None, '-1', 'inf']})
        self.assertEqual(sun_counts(data, 'sol'),
                         dict(sol_positivo=1, sol_cero=1, sol_sin_identificar=3))

    def test_chart_and_table_show_same_total(self):
        data = pd.DataFrame([dict(dataset='Panel', unidad='Distrito × hora', registros=10,
                                  lluvia=2, sin_lluvia=5, lluvia_sin_identificar=3,
                                  sol_positivo=4, sol_cero=1, sol_sin_identificar=5)])
        chart = inventory_chart(data)
        self.assertEqual(sum(sum(trace.x) for trace in chart.data), 10)
        html = inventory_html(data, 'ayuntamiento')
        self.assertIn('Distrito × hora', html)
        self.assertIn('Sol sin identificar', html)
        self.assertNotIn('AEMET', html)

    def test_source_isolation(self):
        municipal = datasets('ayuntamiento')
        aemet = datasets('aemet')
        self.assertEqual(len(municipal), 4)
        self.assertEqual(len(aemet), 5)
        self.assertTrue(all('AEMET' not in spec[0] for spec in municipal))
        self.assertTrue(all(spec[0].startswith('AEMET') for spec in aemet))
        municipal_paths = {path for spec in municipal for path in spec[1]}
        aemet_paths = {path for spec in aemet for path in spec[1]}
        self.assertFalse(municipal_paths & aemet_paths)
        with self.assertRaises(ValueError):
            datasets('conjunto')
