"""Recorrido sintético de cada entrada AEMET y de su actualización automática."""
import csv
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pyspark.sql import SparkSession, functions as F

import training_comparison
import aemet_training
from aemet_hourly import VALUES


class AemetPhasesTest(unittest.TestCase):
    def test_individual_training_updates_table(self):
        spark = (SparkSession.builder.master('local[2]').appName('PruebaFasesAemet')
                 .config('spark.sql.session.timeZone', 'Europe/Madrid')
                 .config('spark.sql.shuffle.partitions', '2').getOrCreate())
        spark.sparkContext.setLogLevel('ERROR')
        try:
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                panel = root / 'panel'
                rows = [(f'{y}-01-01 {h:02}:00:00', str(s), int((h+s) % 4 == 0))
                        for y in (2024, 2025, 2026) for h in range(8) for s in range(5)]
                data = spark.createDataFrame(rows, 'hora string, indicativo string, label int')
                data = data.select('*', F.to_timestamp('hora').alias('fecha_hora')).drop('hora')
                for i, name in enumerate(VALUES):
                    data = data.withColumn(name, (F.hour('fecha_hora') + i).cast('double'))
                data = data.withColumn('cod_distrito', F.col('indicativo').cast('int') + 1)
                labels = root / 'etiquetas'
                data.select('fecha_hora', 'cod_distrito', 'label').write.parquet(str(labels))
                data = data.drop('label').withColumn('prec', F.when(F.hour('fecha_hora') == 0, 'Ip')
                                                    .otherwise(F.col('prec').cast('string')))
                data.write.parquet(str(panel))
                with patch.object(aemet_training, 'MUNICIPAL', labels):
                    self.run_models(spark, root, panel)
        finally:
            spark.stop()

    def run_models(self, spark, root, panel):
        table = root / 'comparacion.csv'
        models = [('03.2', 'lr_estacion'), ('04.2', 'lr_meteo'), ('04.4', 'lr_estacion_meteo'),
                  ('04.6', 'rf_estacion_meteo')]
        for index, (step, name) in enumerate(models, 1):
            script = Path(__file__).resolve().parents[1] / 'src' / 'backend' / f'{step}-train_aemet_{name}.py'
            output = root / name
            argv = [str(script), '--panel', str(panel), '--output', str(output)]
            with patch.object(sys, 'argv', argv), patch.object(training_comparison, 'REPORT', table), \
                 patch.object(spark, 'stop'), patch.object(SparkSession.Builder, 'getOrCreate', return_value=spark):
                runpy.run_path(str(script), run_name='__main__')
            self.assertTrue((output / name / 'metadata').is_dir())
            self.assertTrue((output / 'metricas.csv').is_file())
            with (output / 'predicciones_2025.csv').open() as source:
                predictions = list(csv.DictReader(source, delimiter=';'))
            self.assertEqual(len(predictions), 40)
            with table.open() as source:
                rows = list(csv.DictReader(source, delimiter=';'))
            self.assertEqual(len(rows), index)
            row, = [r for r in rows if r['modelo'] == name]
            self.assertEqual((row['paso'], row['horas_validacion'], row['panel']), (step, '40', str(panel)))
