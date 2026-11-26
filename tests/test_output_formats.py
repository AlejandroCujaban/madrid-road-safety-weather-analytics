"""Comprueba que los CSV conservan métricas anidadas y horas físicas distintas."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyspark.sql import SparkSession, functions as F
from output_formats import report_csv, write_table_csv


class OutputFormatsTest(unittest.TestCase):
    def test_report_fields(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'metricas.json'
            path.write_text(json.dumps({'modelo': {'precision': .2}, 'ausente': None}))
            report_csv(path)
            with path.with_suffix('.csv').open() as source:
                rows = dict(csv.reader(source, delimiter=';'))
            self.assertEqual(rows['modelo.precision'], '0.2')
            self.assertEqual(rows['ausente'], '')

    def test_hour_offsets_and_nulls(self):
        spark = (SparkSession.builder.master('local[2]').appName('PruebaCsv')
                 .config('spark.sql.session.timeZone', 'Europe/Madrid').getOrCreate())
        try:
            frame = spark.createDataFrame([(1792886400,), (1792890000,)], 'hora long')
            frame = frame.select(F.timestamp_seconds('hora').alias('fecha_hora'),
                                 F.lit(None).cast('double').alias('lluvia'))
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / 'horas.csv'
                write_table_csv(frame, path)
                with path.open() as source:
                    rows = list(csv.DictReader(source, delimiter=';'))
                self.assertEqual({r['fecha_hora'] for r in rows},
                                 {'2026-10-25T02:00:00+02:00', '2026-10-25T02:00:00+01:00'})
                self.assertTrue(all(r['lluvia'] == '' for r in rows))
                with self.assertRaises(FileExistsError):
                    write_table_csv(frame, path)
        finally:
            spark.stop()
