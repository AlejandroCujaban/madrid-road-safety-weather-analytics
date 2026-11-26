"""Comprueba los cortes y el recorrido Spark ML con un panel sintético."""

from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from script_modules import load_script

from pyspark.sql import SparkSession

baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
FEATURES = baseline.FEATURES
run_baseline = baseline.run_baseline
split_panel = baseline.split_panel


# ==============================================================================
# PASO 1: Preparar observaciones para los límites y las clases
# QUÉ: Crear un panel pequeño con ambos resultados y años fuera del corte.
# POR QUÉ: La prueba debe detectar una mezcla con 2026 o con años anteriores.
# ==============================================================================
def make_panel(spark):
    rows = [
        (datetime(year, 1, 1, hour), year, district, hour, 1, 1, label, label, 10.0)
        for year in (2018, 2019, 2024, 2025, 2026)
        for district, hour, label in ((1, 0, 0), (2, 1, 1), (1, 2, 0))
    ]
    schema = ("fecha_hora timestamp, anio int, cod_distrito int, hora_del_dia int, "
              "dia_semana int, mes int, label int, num_accidentes int, temperatura double")
    return spark.createDataFrame(rows, schema)


class BaselineTest(unittest.TestCase):
    # ==========================================================================
    # PASO 2: Usar Spark local durante la prueba
    # QUÉ: Arrancar una sesión pequeña con la zona horaria del panel.
    # POR QUÉ: La prueba debe ejercer los estimadores y la recarga reales.
    # ==========================================================================
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("TestModeloBase")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        cls.spark.sparkContext.setLogLevel("ERROR")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 3: Verificar cortes, predictores y artefactos
    # QUÉ: Ejecutar el flujo completo, que comprueba la recarga al guardar.
    # POR QUÉ: Detectar fugas, salidas incompletas y predicciones multiplicadas.
    # ==========================================================================
    def test_train_validate_and_reload(self):
        panel = make_panel(self.spark)
        train, validation = split_panel(panel)
        expected = ["fecha_hora", "cod_distrito", "hora_del_dia", "dia_semana", "mes", "label"]
        self.assertEqual(train.columns, expected)
        self.assertEqual(FEATURES, expected[1:-1])
        self.assertEqual({row.fecha_hora.year for row in train.collect()}, {2019, 2024})
        self.assertEqual({row.fecha_hora.year for row in validation.collect()}, {2025})

        with TemporaryDirectory() as directory:
            output = Path(directory) / "modelo_base"
            run_baseline(panel, output)
            self.assertTrue((output / "modelo").is_dir())
            self.assertTrue((output / "frecuencias_historicas").is_dir())
            for name in ('frecuencias_historicas.csv', 'predicciones_2025.csv', 'metricas.csv'):
                self.assertTrue((output / name).is_file())
            predictions = self.spark.read.parquet(str(output / "predicciones_2025"))
            self.assertEqual(predictions.count(), 3)
            self.assertEqual(predictions.select("cod_distrito", "fecha_hora").distinct().count(), 3)
            metrics = json.loads((output / "metricas.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics["anios_entrenamiento"], list(range(2019, 2025)))
            self.assertIn("PR-AUC", metrics["explicaciones"]["pr_auc"])
            self.assertGreater(len(metrics["ajuste"]["objective_history"]), 0)
            self.assertAlmostEqual(metrics["umbral"], 1 / 3)
            self.assertEqual(metrics["historica"]["matriz_confusion"],
                             {"tn": 2, "fp": 0, "fn": 0, "tp": 1})
