"""Integración Spark de AEMET diario con accidentes y ceros sintéticos."""
import csv
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pyspark.sql import SparkSession

from accidents import ACCIDENT_FIELDS, consolidate_accidents
from aemet_daily import district_daily, join_accidents, make_daily_panel, normalize_daily
from aemet_http import write_csv
from script_modules import load_script

builder = load_script('02.2-build_aemet_dataset')


# ==============================================================================
# PASO 1: Preparar accidentes sintéticos con implicados y un distrito ausente
# QUÉ: Representar cinco registros originales que consolidan cuatro expedientes.
# POR QUÉ: Verificar que la nueva unión no altera la consolidación aceptada.
# ==============================================================================
def accident_rows():
    result = []
    for case, day, district in [('A', '01/01/2019', '1'), ('A', '01/01/2019', '1'),
                                ('B', '01/01/2019', '2'), ('C', '02/01/2019', '1'),
                                ('D', '02/01/2019', None)]:
        row = {field: None for field in ACCIDENT_FIELDS}
        row.update(num_expediente=case, fecha=day, hora='12:00:00', cod_distrito=district,
                   distrito='D'+district if district else None)
        result.append(row)
    return result


def daily_rows():
    return [{'indicativo': 'S1', 'fecha': '2019-01-01', 'tmed': '10,0', 'prec': '0,0'},
            {'indicativo': 'S2', 'fecha': '2019-01-01', 'tmed': '20,0', 'prec': 'Ip'},
            {'indicativo': 'S1', 'fecha': '2019-01-02', 'tmed': '', 'prec': 'Acum'}]


class AemetDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[2]').appName('PruebaAemetDiario')
                     .config('spark.sql.session.timeZone', 'Europe/Madrid')
                     .config('spark.sql.shuffle.partitions', '2').getOrCreate())
        cls.spark.sparkContext.setLogLevel('ERROR')

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 2: Distinguir cero, Ip, Acum y datos ausentes
    # QUÉ: Probar la agregación espacial y conservar cuatro accidentes al unir.
    # POR QUÉ: La red no debe multiplicar casos ni inventar clima para un distrito.
    # ==========================================================================
    def test_daily_aggregation_and_panel(self):
        raw = self.spark.createDataFrame(daily_rows())
        stations = self.spark.createDataFrame([('S1', '1', 'incluida'), ('S2', '1', 'incluida')],
                                               'indicativo string, cod_distrito string, estado string')
        normalized = normalize_daily(raw).orderBy('fecha_accidente', 'indicativo').collect()
        self.assertEqual([r.aemet_prec_diaria for r in normalized], [0.0, None, None])
        weather = district_daily(raw, stations)
        first = weather.orderBy('fecha_accidente').first()
        self.assertEqual((first.aemet_tmed_diaria, first.aemet_prec_diaria, first.n_aemet_prec_diaria), (15.0, 0.0, 1))
        self.assertEqual(first.aemet_n_prec_ip, 1)
        fields = ['num_expediente', *ACCIDENT_FIELDS]
        source = self.spark.createDataFrame([tuple(r.get(f) for f in fields) for r in accident_rows()],
                                            ', '.join(f'`{f}` string' for f in fields))
        accidents, _ = consolidate_accidents(source)
        accidents = accidents.withColumn('cod_distrito', accidents.cod_distrito.cast('int'))
        joined = join_accidents(accidents, weather)
        self.assertEqual(joined.count(), 4)
        self.assertIsNone(joined.filter("num_expediente = 'B'").first().aemet_tmed_diaria)
        districts = self.spark.createDataFrame([(1, 'D1'), (2, 'D2')], 'cod_distrito int, distrito string')
        panel, included = make_daily_panel(self.spark, accidents, weather, districts, date(2019, 1, 1), date(2019, 1, 2))
        self.assertEqual(included, 3)
        self.assertEqual(panel.count(), 4)
        self.assertEqual(panel.filter('label = 0').count(), 1)
        with self.assertRaisesRegex(ValueError, 'repetidas'):
            district_daily(raw.unionByName(raw.limit(1)), stations)
        with self.assertRaisesRegex(ValueError, 'ajenas'):
            district_daily(raw, stations.filter("indicativo = 'S1'"))

    # ==========================================================================
    # PASO 3: Ejecutar el script contra archivos sintéticos y releer sus salidas
    # QUÉ: Guardar las tablas y el informe, sin expedientes ni temporales publicados.
    # POR QUÉ: Probar las rutas, exportación, recuentos y rechazo de sobrescritura.
    # ==========================================================================
    def test_script_outputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = self.prepare_files(root)
            with patch.object(builder, 'ROOT', root):
                builder.run(self.spark, args)
                with self.assertRaises(FileExistsError):
                    builder.run(self.spark, args)
            report = json.loads((args.output / 'calidad.json').read_text())
            self.assertEqual((report['casillas'], report['positivas'], report['negativas']), (4, 3, 1))
            self.assertEqual(report['filas_accidentes'], 4)
            saved = self.spark.read.parquet(str(args.output / 'panel_distrito_dia'))
            self.assertEqual(saved.count(), 4)
            with (args.output / 'accidentes_aemet_diario.csv').open() as source:
                reader = csv.DictReader(source, delimiter=';')
                self.assertNotIn('num_expediente', reader.fieldnames)
                self.assertEqual(len(list(reader)), 4)
            self.assertFalse(any(p.name.startswith('.') for p in args.output.iterdir()))
            self.assertEqual(report['nulos_por_variable']['aemet_tmed_diaria']['filas'], 3)

    # ==========================================================================
    # PASO 4: Guardar entradas independientes bajo una raíz temporal
    # QUÉ: Reproducir la estructura de fuentes con dos distritos y tres mediciones.
    # POR QUÉ: La integración no debe leer los datos originales del usuario.
    # ==========================================================================
    def prepare_files(self, root):
        accident_dir = root / 'data/accidentes'
        accident_dir.mkdir(parents=True)
        write_csv(accident_dir / 'accidentes-2019.csv', accident_rows(), ['num_expediente', *ACCIDENT_FIELDS])
        (root / 'config').mkdir()
        (root / 'config/districts.json').write_text(json.dumps({'distritos': {'1': 'D1', '2': 'D2'}}))
        stations = root / 'stations.csv'
        write_csv(stations, [{'indicativo': s, 'cod_distrito': 1, 'estado': 'incluida'} for s in ('S1', 'S2')],
                  ['indicativo', 'cod_distrito', 'estado'])
        daily = root / 'daily.csv'
        write_csv(daily, daily_rows(), ['indicativo', 'fecha', 'tmed', 'prec'])
        return SimpleNamespace(estaciones=stations, diarios=daily, output=root / 'output',
                               desde=date(2019, 1, 1), hasta=date(2019, 1, 2))
