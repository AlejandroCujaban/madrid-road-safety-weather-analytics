"""Recorrido sintético completo de predicción, cierre, recuperación y evaluación."""
from datetime import date, datetime
from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pyspark.ml import Pipeline
from pyspark.sql import SparkSession

from script_modules import load_script
import replay_stream

replay = import_module("05-streaming")
gbt = load_script("03.4-train_ayuntamiento_gbt_calendario")


# ==============================================================================
# PASO 1: Crear un modelo pequeño y dos horas de observaciones sintéticas
# QUÉ: Guardar un pipeline compatible y cuatro franjas sin datos personales.
# POR QUÉ: Probar el streaming real sin depender de los entrenamientos manuales.
# ==============================================================================
def prepare_sources(spark, directory, hours):
    panel = directory / "panel"
    artifact = directory / "modelo"
    train_rows = [(d, h, week, 3, h % 2) for d in (1, 2) for h in range(24) for week in (1, 2)]
    train = spark.createDataFrame(train_rows, "cod_distrito int, hora_del_dia int, dia_semana int, mes int, label int")
    stages = gbt.preprocessing().getStages() + [gbt.classifier({"maxIter": 2, "maxDepth": 2}, 1/3)]
    Pipeline(stages=stages).fit(train).save(str(artifact / "GBT_A"))
    metadata = {"modelo": "GBT_A", "con_meteorologia": False,
                "anios_entrenamiento": list(range(2019, 2025)), "validacion": 2025, "umbral": 1/3}
    (artifact / "metricas.json").write_text(json.dumps(metadata))
    rows = []
    for index, hour in enumerate(hours):
        for district in (1, 2):
            count = index + 1 if district == 1 else 0
            rows.append((datetime.fromtimestamp(hour, replay.ZONE), 2026, district, count, int(count > 0)))
    spark.createDataFrame(rows, "fecha_hora timestamp, anio int, cod_distrito int, num_accidentes int, label int").write.parquet(str(panel))
    return panel, artifact


class StreamingFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("PruebaFlujoStreaming")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        cls.spark.sparkContext.setLogLevel("ERROR")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 2: Detectar un modelo pendiente antes de escribir salidas
    # QUÉ: Comprobar los requisitos con rutas ausentes.
    # POR QUÉ: Una ejecución fallida no debe dejar checkpoints o carpetas nuevas.
    # ==========================================================================
    def test_missing_inputs(self):
        with TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no_existe"
            with patch.object(replay, "PANEL", missing):
                with self.assertRaisesRegex(ValueError, "03.4"):
                    replay.check_inputs()
            self.assertFalse(missing.exists())

    # ==========================================================================
    # PASO 3: Reanudar dos consultas y evaluar el tramo cerrado
    # QUÉ: Detener tras una hora y completar la segunda desde sus checkpoints.
    # POR QUÉ: Predicciones previas, offsets y resultados deben conservarse.
    # ==========================================================================
    def test_forecast_resume_and_evaluate(self):
        hours = replay.day_hours(date(2026, 3, 15))[:2]
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            panel, artifact = prepare_sources(self.spark, directory, hours)
            with patch.object(replay, "PANEL", panel), patch.object(replay, "ARTIFACT", artifact), \
                 patch.object(replay_stream, "ARTIFACT", artifact):
                replay.check_inputs()
                root = directory / "salida"
                replay.prepare_execution(root, date(2026, 3, 15), "nueva")
                for name in ("calendario", "accidentes"):
                    (root / name).mkdir()
                replay.replay(self.spark, root, hours, [1, 2], 1)
                first = (root / "predicciones" / f"{hours[0]}.json").read_bytes()
                query_id = (root / "checkpoint_calendario/metadata").read_bytes()
                self.assertEqual(json.loads((root / "estado.json").read_text())["estado"], "detenida")
                replay.prepare_execution(root, date(2026, 3, 15), "reanudar")
                replay.replay(self.spark, root, hours, [1, 2], None)
                self.assertEqual(first, (root / "predicciones" / f"{hours[0]}.json").read_bytes())
                self.assertEqual(query_id, (root / "checkpoint_calendario/metadata").read_bytes())
                replay.validate(self.spark, root, hours, [1, 2])
                result = json.loads((root / "evaluacion.json").read_text())
                self.assertTrue((root / 'evaluacion.csv').is_file())
                self.assertTrue((root / 'predicciones' / f'{hours[0]}.csv').is_file())
                self.assertTrue((root / 'cerradas' / f'{hours[0]}.csv').is_file())
                self.assertEqual((result["franjas"], result["accidentes"], result["diferencias_batch"]), (4, 3, 0))
                self.assertIn("PR-AUC", result["explicaciones"]["pr_auc"])
                (artifact / "metricas.json").write_text((artifact / "metricas.json").read_text() + "\n")
                with self.assertRaisesRegex(ValueError, "modelo"):
                    replay.prepare_execution(root, date(2026, 3, 15), "reanudar")
