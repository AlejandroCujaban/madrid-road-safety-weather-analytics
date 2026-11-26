"""Comprueba la importación histórica, actualización y separación entre muestras."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from training_comparison import report_rows, update_table, ranked_rows


class TrainingComparisonTest(unittest.TestCase):
    def test_references_and_latest_execution(self):
        scores = dict(pr_auc=.2, precision=.3, recall=.4, f1=.34, brier=.09,
                      matriz_confusion=dict(tp=2, fp=1, tn=8, fn=1))
        info = dict(validacion=2025, entrenamiento=[2019, 2024], umbral=.1,
                    modelo='LR_METEO', meteorologica=scores, historica=scores, logistica=scores)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'metricas.json'
            path.write_text(json.dumps(info))
            first, = report_rows(path)
            self.assertEqual(first['modelo'], 'LR_METEO')
            other, = report_rows(path, root / 'otro_panel')
            newer = dict(first, fecha_metricas_utc='2099-01-01', brier=.07)
            table = root / 'tabla.csv'
            update_table([first, other, newer], table)
            update_table([first], table)
            with table.open() as source:
                saved = list(csv.DictReader(source, delimiter=';'))
            self.assertEqual(len(saved), 2)
            self.assertEqual({r['brier'] for r in saved}, {'0.07', '0.09'})
            self.assertTrue(all(r['horas_validacion'] == '12' for r in saved))

    def test_old_and_new_aemet(self):
        scores = dict(pr_auc=.2, precision=.3, recall=.4, f1=.34, brier=.09,
                      matriz_confusion=dict(tp=2, fp=1, tn=8, fn=1))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'metricas.json'
            models = dict.fromkeys(['lr_estacion', 'lr_meteo', 'lr_estacion_meteo', 'rf_estacion_meteo'], scores)
            info = dict(modelos=models, muestras={}, anio_validacion=2025, anios_entrenamiento=[2019, 2024], umbral=.1)
            path.write_text(json.dumps(info))
            self.assertEqual({r['paso'] for r in report_rows(path)}, {'03.2', '04.2', '04.4', '04.6'})
            info.update(modelos={'lr_estacion': scores}, panel=str(path.parent / 'panel_nuevo'))
            path.write_text(json.dumps(info))
            row, = report_rows(path)
            self.assertEqual(row['panel'], info['panel'])
            self.assertEqual(row['horas_positivas'], 3)

    def test_podium_and_update_existing_table(self):
        scores = dict(pr_auc=.2, precision=.3, recall=.4, f1=.34, brier=.09,
                      matriz_confusion=dict(tp=2, fp=1, tn=8, fn=1))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'metricas.json'
            info = dict(validacion=2025, entrenamiento=[2019, 2024], umbral=.1,
                        historica=scores, logistica=scores)
            path.write_text(json.dumps(info))
            historical, logistic = report_rows(path)
            table = root / 'tabla.csv'
            update_table([historical, logistic], table)
            updated = dict(logistic, pr_auc=.3, fecha_metricas_utc='2099-01-01')
            update_table([updated], table)
            with table.open() as source:
                rows = list(csv.DictReader(source, delimiter=';'))
            self.assertEqual([(r['modelo'], r['posicion']) for r in rows],
                             [('logistica', '1'), ('historica', '2')])
            self.assertTrue(all(r['paso'] == '03.1' for r in rows))

    def test_numeric_order_and_ties(self):
        common = dict(dataset='Ayuntamiento', panel='panel', validacion=2025)
        rows = [dict(common, modelo='A', pr_auc='0.2', brier='0.1'),
                dict(common, modelo='B', pr_auc='0.3', brier='0.2'),
                dict(common, modelo='C', pr_auc='0.3', brier='0.1'),
                dict(common, modelo='D', pr_auc='0.3', brier='0.1')]
        result = ranked_rows(rows)
        self.assertEqual([(r['modelo'], r['posicion']) for r in result],
                         [('C', 1), ('D', 1), ('B', 3), ('A', 4)])
