"""Comprueba imputación temporal y emparejamiento con mediciones sintéticas."""

import unittest
from pyspark.sql import SparkSession, functions as F

from test_baseline import make_panel
from importlib import import_module

baseline = import_module("03-train_baseline")
KEYS = baseline.KEYS
fit_model = baseline.fit_model
split_panel = baseline.split_panel
from model_scripts import load_script

meteorology = load_script("04.1-train_weather")
BOUNDS = meteorology.BOUNDS
paired_predictions = meteorology.paired_predictions
weather_stages = meteorology.weather_stages


class WeatherTest(unittest.TestCase):
    # ==========================================================================
    # PASO 1: Crear un panel con lluvia cero, ausencias y una anomalía
    # QUÉ: Cambiar la lluvia positiva en validación y reservar los años restantes.
    # POR QUÉ: La media imputada permite detectar si se ajustó con datos futuros.
    # ==========================================================================
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("TestMeteorologia")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        panel = make_panel(cls.spark)
        rain = (F.when(F.col("hora_del_dia") == 0, 0.0)
                .when(F.col("hora_del_dia") == 2, -1.0)
                .when(F.col("anio") <= 2024, 4.0).otherwise(100.0))
        panel = panel.withColumn("precipitacion", rain)
        panel = panel.withColumn("humedad_relativa", F.when(F.col("label") == 1, 70.0))
        panel = panel.withColumn("velocidad_viento", F.when(F.col("label") == 1, 2.0)
                                 .otherwise(float("inf")))
        train, cls.valid = split_panel(panel, BOUNDS)
        stages, inputs = weather_stages()
        cls.model = fit_model(train, 1/3, stages, inputs)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 2: Verificar valores observados e imputados
    # QUÉ: Comparar tres horas con lluvia cero, positiva e inválida.
    # POR QUÉ: La media de entrenamiento es dos y debe conservarse en validación.
    # ==========================================================================
    def test_observations_and_missing_flags(self):
        scored = self.model.transform(self.valid).orderBy("hora_del_dia")
        rows = scored.select("precipitacion_imputada", "precipitacion_ausente",
                             "humedad_relativa_ausente", "velocidad_viento_ausente").collect()
        self.assertEqual([tuple(row) for row in rows],
                         [(0, 0, 1, 1), (100, 0, 0, 0), (2, 1, 1, 1)])

    # ==========================================================================
    # PASO 3: Rechazar una referencia incompleta o duplicada
    # QUÉ: Alterar una casilla en una referencia sintética.
    # POR QUÉ: Una unión interna ocultaría pérdidas y una duplicación sesgaría métricas.
    # ==========================================================================
    def test_same_observations(self):
        baseline = self.valid.select(*KEYS, "label")
        for name in ("historica", "logistica"):
            baseline = baseline.withColumn(f"probabilidad_{name}", F.lit(0.25))
        paired, summary = paired_predictions(self.model, self.valid, baseline, 1/3)
        paired.unpersist()
        self.assertEqual(summary["filas"], 3)
        duplicated = baseline.unionByName(baseline.limit(1))
        for invalid in (baseline.limit(2), duplicated, baseline.withColumn("label", 1 - F.col("label"))):
            with self.assertRaisesRegex(ValueError, "no coinciden"):
                paired_predictions(self.model, self.valid, invalid, 1/3)
