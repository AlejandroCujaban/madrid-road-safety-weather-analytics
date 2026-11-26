"""Pruebas sintéticas del experimento temporal con árboles."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pyspark.ml import Pipeline, PipelineModel
from pyspark.sql import SparkSession, functions as F

from test_baseline import make_panel
from script_modules import load_script

baseline = load_script("03.1-train_ayuntamiento_lr_calendario")
FEATURES = baseline.FEATURES
split_panel = baseline.split_panel
from weather_features import BOUNDS

MODELS = [load_script(name) for name in (
    "03.3-train_ayuntamiento_rf_calendario", "04.3-train_ayuntamiento_rf_meteo", "03.4-train_ayuntamiento_gbt_calendario", "04.5-train_ayuntamiento_gbt_meteo")]
metrics = MODELS[0].metrics
verify_sample = MODELS[0].verify_sample


class TreeTest(unittest.TestCase):
    # ==========================================================================
    # PASO 1: Preparar los mismos cortes y entradas que en el experimento
    # QUÉ: Introducir ceros y lluvia ausente en un panel pequeño.
    # POR QUÉ: Los modelos deben poder reutilizar el mismo esquema en inferencia.
    # ==========================================================================
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("PruebaArboles")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        panel = make_panel(cls.spark)
        rain = F.when(F.col("hora_del_dia") == 0, 0.0).when(F.col("label") == 1, 6.0)
        panel = panel.withColumn("precipitacion", rain)
        panel = panel.withColumn("humedad_relativa", F.lit(50.0))
        panel = panel.withColumn("velocidad_viento", F.lit(3.0))
        # El corte interno necesita más filas que categorías, incluido «desconocido».
        extra = panel.where("anio = 2019").withColumn("anio", F.lit(2020))
        extra = extra.withColumn("fecha_hora", F.expr("fecha_hora + INTERVAL 1 YEAR"))
        panel = panel.unionByName(extra)
        cls.panel = panel
        cls.train, cls.valid = split_panel(panel, BOUNDS)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 2: Verificar compatibilidad, preparación, persistencia y recarga
    # QUÉ: Puntuar las cuatro variantes antes y después de guardar su pipeline.
    # POR QUÉ: La recarga debe preservar imputación, categorías y probabilidades.
    # ==========================================================================
    def test_round_trip(self):
        for module in MODELS:
            params = {"numTrees": 2} if module.NAME.startswith("RF") else {"maxIter": 2}
            with self.subTest(model=module.NAME), TemporaryDirectory() as tmp:
                stages = module.preprocessing().getStages()
                self.assertEqual(stages[-2].getInputCols(), FEATURES)
                model = Pipeline(stages=stages + [module.classifier(params, 0.1)]).fit(self.train)
                path = str(Path(tmp) / "modelo")
                model.save(path)
                loaded = PipelineModel.load(path)
                before = module.predict(model, self.valid, "test", 0.1).orderBy("fecha_hora").collect()
                after = module.predict(loaded, self.valid, "test", 0.1).orderBy("fecha_hora").collect()
                self.assertEqual(before, after)
                if module.NAME.endswith("_B"):
                    missing = loaded.transform(self.valid).filter("precipitacion_ausente = 1")
                    self.assertEqual(missing.first().precipitacion_imputada, 3.0)

    # ==========================================================================
    # PASO 3: Contrastar probabilidades y etiquetas con resultados conocidos
    # QUÉ: Simular una predicción correcta por clase y un falso positivo.
    # POR QUÉ: Verificar el significado del umbral y el sentido de PR-AUC y Brier.
    # ==========================================================================
    def test_metrics_and_pairing(self):
        scored = self.valid.withColumn("probabilidad_test",
                                       F.when(F.col("label") == 1, 0.8)
                                       .when(F.col("hora_del_dia") == 0, 0.2).otherwise(0.05))
        scored = scored.withColumn("prediccion_test", (F.col("probabilidad_test") > 0.1).cast("int"))
        scored = scored.withColumn("en_panel", F.lit(True))
        self.assertEqual(verify_sample(scored, ["test"], 3)["positivas"], 1)
        result = metrics(scored, "test")
        self.assertEqual(result["matriz_confusion"], {"tp": 1, "tn": 1, "fp": 1, "fn": 0})
        for key in ("roc_auc", "pr_auc"):
            self.assertAlmostEqual(result[key], 1.0)
        self.assertAlmostEqual(result["accuracy"], 2 / 3)
        self.assertAlmostEqual(result["brier"], (0.04 + 0.04 + 0.0025) / 3)
        changed = scored.select("fecha_hora", "cod_distrito", (1-F.col("label")).alias("label"),
                                "probabilidad_test")
        joined = scored.drop("probabilidad_test").join(changed, ["fecha_hora", "cod_distrito", "label"], "full")
        for invalid in (joined, scored.unionByName(scored), scored.limit(2)):
            with self.assertRaises(ValueError):
                verify_sample(invalid, ["test"], 3)

    # ==========================================================================
    # PASO 4: Ejecutar una variante sin entrenar las demás
    # QUÉ: Seleccionar un RF pequeño con el corte temporal real del experimento.
    # POR QUÉ: El paso individual debe guardar solo el modelo solicitado.
    # ==========================================================================
    def test_single_model_selection(self):
        module = MODELS[0]
        candidates = [{"numTrees": 2, "maxDepth": 2}]
        with TemporaryDirectory() as tmp, patch.object(module, "CANDIDATES", candidates):
            directory = Path(tmp)
            selected = module.fit_model(self.train, directory, 1/3)
            self.assertEqual(list(selected), ["RF_A"])
            self.assertEqual([p.name for p in directory.iterdir()], ["RF_A"])
            self.assertEqual(selected["RF_A"]["seleccion"], candidates[0])
            self.assertEqual(len(selected["RF_A"]["candidatos_2024"]), 1)
        for module in MODELS:
            report = module.describe(1/3, {}, {}, {})
            self.assertEqual(report["modelo"], module.NAME)
            self.assertEqual(report["anios_entrenamiento"], list(range(2019, 2025)))
            self.assertEqual("precipitacion" in report["features"], module.NAME.endswith("_B"))

    # ==========================================================================
    # PASO 5: Publicar una ejecución individual completa con referencias sintéticas
    # QUÉ: Guardar predicciones y JSON explicado, y rechazar la repetición de salida.
    # POR QUÉ: Verificar el recorrido nuevo sin usar datos personales o reales.
    # ==========================================================================
    def test_single_model_artifacts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare_references(root)
            for module in MODELS:
                self.check_artifacts(module, root)

    # ==========================================================================
    # PASO 6: Crear referencias completas con probabilidades conocidas
    # QUÉ: Guardar el panel pequeño y las tres estimaciones anteriores.
    # POR QUÉ: La integración debe detectar cambios de muestra o métricas.
    # ==========================================================================
    def prepare_references(self, root):
        self.panel.write.parquet(str(root / "02-panel_distrito_hora"))
        previous = root / "04.1-modelo_meteorologico"
        base = root / "03.1-ayuntamiento_lr_calendario"
        base.mkdir()
        scored = self.valid.select("cod_distrito", "fecha_hora", "label")
        stored = {"umbral": 1/3}
        for name in ("logistica", "historica", "meteorologica"):
            scored = scored.withColumn(f"probabilidad_{name}", F.lit(0.25))
            scored = scored.withColumn(f"prediccion_{name}", F.lit(0))
            stored[name] = metrics(scored, name)
        scored.write.parquet(str(previous / "predicciones_2025"))
        scored.drop("probabilidad_meteorologica", "prediccion_meteorologica").write.parquet(str(base / "predicciones_2025"))
        for directory in (base, previous):
            (directory / "metricas.json").write_text(json.dumps(stored))

    # ==========================================================================
    # PASO 7: Verificar cada flujo independiente y sus salidas
    # QUÉ: Entrenar un candidato pequeño, recargar y comprobar JSON y predicciones.
    # POR QUÉ: Cada archivo numerado contiene ahora su propio flujo completo.
    # ==========================================================================
    def check_artifacts(self, module, root):
        params = {"numTrees": 2, "maxDepth": 2} if module.NAME.startswith("RF") else {"maxIter": 2, "maxDepth": 2}
        with self.subTest(model=module.NAME), patch.object(module, "CANDIDATES", [params]), \
             patch.object(module, "PROCESSED", root):
            output = root / module.NAME
            module.run(self.spark, output)
            with self.assertRaises(FileExistsError):
                module.run(self.spark, output)
            report = json.loads((output / "metricas.json").read_text())
            self.assertEqual(report["muestra_2025"]["claves"], 3)
            self.assertEqual(report["modelo"], module.NAME)
            self.assertIn("logistica", report["resumen_validacion"]["diferencias_modelo_menos_referencia"])
            self.assertEqual(self.spark.read.parquet(str(output / "predicciones_2025")).count(), 3)
            self.assertTrue((output / module.NAME).is_dir())
            self.assertTrue((output / 'predicciones_2025.csv').is_file())
            self.assertTrue((output / 'metricas.csv').is_file())
