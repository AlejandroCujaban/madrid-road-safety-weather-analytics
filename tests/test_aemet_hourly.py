"""Comprueba años completos y reconstrucción de lluvia desde la hora UTC original."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyspark.sql import SparkSession, functions as F

from aemet_hourly import calendar, prepare_daily, rainfall_peaks, spread_rain, build_panel
from output_formats import write_table_csv


class AemetHourlyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[2]').appName('PruebaLluviaAemet')
                     .config('spark.sql.session.timeZone', 'Europe/Madrid')
                     .config('spark.sql.shuffle.partitions', '2').getOrCreate())
        cls.spark.sparkContext.setLogLevel('ERROR')

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def stations(self):
        return self.spark.createDataFrame([('S1', '3', 'Retiro', 'incluida')],
                                          'indicativo string, cod_distrito string, distrito string, estado string')

    def daily(self):
        rows = [('2024-01-01', 'S1', '10,0', '23:45', '12,0', '5,0'),
                ('2024-01-03', 'S1', '8,0', 'Varias', '5,0', None),
                ('2024-01-04', 'S1', '6,0', '', '2,0', '7,0'),
                ('2024-01-05', 'S1', '-0,3', '15:00', 'Ip', '8,0')]
        schema = 'fecha string, indicativo string, pintMax string, horaPIntMax string, prec string, tmed string'
        return prepare_daily(self.spark.createDataFrame(rows, schema))

    def test_full_leap_year_and_dst(self):
        hours = calendar(self.spark, self.stations(), 2024, 2024)
        self.assertEqual(hours.count(), 366 * 24)
        self.assertEqual(hours.select('fecha_hora').distinct().count(), 366 * 24)
        days = hours.groupBy(F.to_date('fecha_hora').alias('fecha')).count()
        result = {str(r.fecha): r['count'] for r in days.collect()}
        self.assertEqual(result['2024-03-31'], 23)
        self.assertEqual(result['2024-10-27'], 25)
        self.assertEqual(result['2024-02-29'], 24)

    def test_peak_utc_midnight_and_unknown_hours(self):
        rain = spread_rain(rainfall_peaks(self.daily()))
        rows = rain.orderBy('fecha_hora').collect()
        self.assertEqual([r.pintMax for r in rows], [5., 10., 5.])
        local = rain.select(F.date_format('fecha_hora', 'yyyy-MM-dd HH:mm').alias('hora'))
        self.assertEqual({r.hora for r in local.collect()},
                         {'2024-01-01 23:00', '2024-01-02 00:00', '2024-01-02 01:00'})

    def test_source_columns_missing_days_and_csv(self):
        raw = self.daily()
        hours = calendar(self.spark, self.stations(), 2024, 2024)
        panel = build_panel(hours, raw)
        expected = {'fecha_hora', 'cod_distrito', 'distrito', *raw.drop('_fecha').columns}
        self.assertEqual(set(panel.columns), expected)
        self.assertEqual(panel.count(), 366 * 24)
        unknown = panel.filter("fecha = '2024-01-03'")
        self.assertEqual(unknown.filter('pintMax != 0').count(), 0)
        absent = panel.filter("fecha = '2024-12-31'")
        self.assertEqual(absent.filter('pintMax = 0 AND tmed IS NULL').count(), 24)
        self.assertEqual(panel.filter("prec = 'Ip'").count(), 24)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'panel.csv'
            write_table_csv(panel.limit(3), path)
            self.assertIn('fecha_hora;', path.read_text().splitlines()[0])

    def test_overlaps_use_maximum(self):
        peaks = self.spark.createDataFrame([('S1', '2024-01-01T10:00:00Z', 10.),
                                            ('S1', '2024-01-01T11:00:00Z', 8.)],
                                           'indicativo string, _pico string, _intensidad double')
        peaks = peaks.withColumn('_pico', F.to_timestamp('_pico'))
        rain = spread_rain(peaks)
        self.assertEqual([r.pintMax for r in rain.orderBy('fecha_hora').collect()], [5., 10., 8., 4.])
        self.assertEqual(rain.select('indicativo', 'fecha_hora').distinct().count(), 4)
