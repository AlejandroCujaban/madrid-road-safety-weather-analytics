"""Equivalencia batch, cortes temporales y recuperación real de Poisson A."""
from datetime import date, datetime
import hashlib
from importlib import import_module
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pyspark.ml import Pipeline
from pyspark.ml.regression import GeneralizedLinearRegression
from pyspark.sql import SparkSession, functions as F

from count_experiments import feature_spec
from count_panels import HOURLY_HISTORY, hourly_history
from count_training import feature_stages
import replay_poisson as poisson
import replay_stream

replay = import_module("05-streaming")


# ==============================================================================
# PASO 1: Fabricar recuentos completos con patrones que no son constantes
# QUÉ: Dos distritos y 35 días previos más las horas que se van a predecir.
# POR QUÉ: Así las ventanas y retardos tienen resultados comprobables sin personas.
# ==============================================================================
def synthetic_rows(first, hours=2):
    rows = []
    for instant in range(first - poisson.HISTORY_DAYS * 86400, first + hours * 3600, 3600):
        for district in (1, 2):
            count = int((instant // 3600 + district) % 5 == 0)
            rows.append({"hora": instant, "cod_distrito": district, "num_accidentes": count})
    return rows


def synthetic_panel(spark, rows):
    data = [(r["hora"], r["cod_distrito"], r["num_accidentes"]) for r in rows]
    frame = spark.createDataFrame(data, "instante long, cod_distrito int, accidentes long")
    frame = frame.withColumn("fecha_hora", F.timestamp_seconds("instante"))
    frame = frame.withColumn("fecha", F.to_date("fecha_hora"))
    frame = frame.withColumn("hora", F.hour("fecha_hora"))
    frame = frame.withColumn("dia_semana", F.pmod(F.dayofweek("fecha") + 5, F.lit(7)) + 1)
    frame = frame.withColumn("mes", F.month("fecha"))
    frame = frame.withColumn("anio", F.year("fecha"))
    return frame.withColumn("label", (F.col("accidentes") > 0).cast("int"))


# ==============================================================================
# PASO 2: Guardar un Poisson pequeño con el mismo contrato de variables
# QUÉ: Ajustar las etapas originales y escribir metadatos compatibles.
# POR QUÉ: La integración debe cargar un PipelineModel real, no simular su salida.
# ==============================================================================
def synthetic_model(spark, artifact, messages):
    train = []
    for index in range(336):
        row = dict(messages[index % len(messages)])
        # La prueba debe cubrir las categorías que encontrará al reanudar.
        row["hora_semana"] = index % 168
        row["mes"] = index % 12 + 1
        row["accidentes"] = float(index % 3 == 0)
        train.append(row)
    estimator = GeneralizedLinearRegression(labelCol="accidentes", predictionCol="prediccion",
                                           family="poisson", link="log", regParam=0.1, maxIter=5)
    spec = feature_spec("horario", None, None)
    Pipeline(stages=feature_stages(estimator, True, spec)).fit(spark.createDataFrame(train)).save(str(artifact / "modelo"))
    metadata = {"nivel": "horario", "distrito": "todos", "meteorologia": "sin meteorología",
                "mejor_por_validacion": "GLM Poisson", "anios_entrenamiento": list(range(2019, 2025)),
                "validacion": 2025, "umbral": 0.1, "variables": spec}
    (artifact / "metricas.json").write_text(json.dumps(metadata))


class PoissonStreamingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("PruebaPoissonStreaming")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        cls.spark.sparkContext.setLogLevel("ERROR")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 3: Comparar las siete features con Spark alrededor de ambos cambios DST
    # QUÉ: Comprobar primavera y la segunda hora repetida de octubre.
    # POR QUÉ: Un lag de 24 instantes no siempre es la misma hora local del día previo.
    # ==========================================================================
    def test_features_match_batch_at_dst(self):
        moments = [datetime(2026, 3, 29, 3, tzinfo=poisson.ZONE),
                   datetime(2026, 10, 25, 2, tzinfo=poisson.ZONE, fold=1)]
        for moment in moments:
            first = int(moment.timestamp())
            rows = synthetic_rows(first, 1)
            history = {(r["cod_distrito"], r["hora"]): r["num_accidentes"] for r in rows if r["hora"] < first}
            batch = hourly_history(synthetic_panel(self.spark, rows))
            actual = batch.filter((F.col("instante") == first) & (F.col("cod_distrito") == 1)).first()
            online = poisson.history_features(history, 1, first, [1, 2])
            for name in HOURLY_HISTORY:
                self.assertAlmostEqual(online[name], actual[name], places=12, msg=f"{moment}: {name}")

    # ==========================================================================
    # PASO 4: Alterar las observaciones presentes y futuras sin cambiar la emisión
    # QUÉ: Introducir cierres de t y t+1 en el directorio, con recuentos enormes.
    # POR QUÉ: Las features emitidas en t solo pueden utilizar cierres anteriores.
    # ==========================================================================
    def test_current_and_future_outcomes_are_ignored(self):
        first = int(datetime(2026, 3, 15, tzinfo=poisson.ZONE).timestamp())
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = [r for r in synthetic_rows(first) if r["hora"] < first]
            replay_stream.save_json(root / "historial/inicial.json", seed)
            before = poisson.calendar_messages(root, first, [1, 2])
            for hour in (first, first + 3600):
                replay_stream.save_json(root / "cerradas" / f"{hour}.json",
                                        [{"hora": hour, "cod_distrito": 1, "num_accidentes": 9999}])
            self.assertEqual(before, poisson.calendar_messages(root, first, [1, 2]))
            with self.assertRaisesRegex(ValueError, "completo"):
                poisson.validate_seed(seed[:-1], first, [1, 2])

    # ==========================================================================
    # PASO 5: Reanudar las consultas con historial y comprobar el artefacto guardado
    # QUÉ: Primera hora, reinicio y segunda hora sin modificar la primera emisión.
    # POR QUÉ: La recuperación debe reconstruir features solo de cierres confirmados.
    # ==========================================================================
    def test_resume_and_reconcile(self):
        hours = replay.day_hours(date(2026, 3, 15))[:2]
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "salida"
            panel, artifact = Path(tmp) / "panel", Path(tmp) / "modelo"
            frame = synthetic_panel(self.spark, synthetic_rows(hours[0]))
            frame.withColumnRenamed("accidentes", "num_accidentes").write.parquet(str(panel))
            initial = [r for r in synthetic_rows(hours[0]) if r["hora"] < hours[0]]
            replay_stream.save_json(root / "historial/inicial.json", initial)
            seed = root / "historial/inicial.json"
            seed.with_suffix(".sha256").write_text(hashlib.sha256(seed.read_bytes()).hexdigest())
            synthetic_model(self.spark, artifact, poisson.calendar_messages(root, hours[0], [1, 2]))
            with patch.object(replay, "PANEL", panel), patch.object(replay, "ARTIFACT", artifact), \
                 patch.object(replay, "MODEL_NAME", "GLM_CONTEO_A"), \
                 patch.object(replay_stream, "ARTIFACT", artifact), \
                 patch.object(replay_stream, "MODEL_NAME", "GLM_CONTEO_A"):
                self.check_resume(root, panel, hours)

    def check_resume(self, root, panel, hours):
        replay.check_inputs()
        for folder in ("calendario", "accidentes"):
            (root / folder).mkdir()
        replay.replay(self.spark, root, hours, [1, 2], 1)
        output = root / "predicciones" / f"{hours[0]}.json"
        before = output.read_bytes()
        identity = (root / "checkpoint_calendario/metadata").read_bytes()
        replay.replay(self.spark, root, hours, [1, 2], None)
        self.assertEqual(output.read_bytes(), before)
        self.assertEqual((root / "checkpoint_calendario/metadata").read_bytes(), identity)
        messages = [json.loads(line) for line in (root / "calendario" / f"{hours[1]}.json").read_text().splitlines()]
        closed = json.loads((root / "cerradas" / f"{hours[0]}.json").read_text())
        self.assertEqual([m["lag_1h"] for m in messages], [r["num_accidentes"] for r in closed])
        self.assertTrue(all(m["historial_hasta"] < hours[1] for m in messages))
        replay.validate(self.spark, root, hours, [1, 2])
        report = json.loads((root / "evaluacion.json").read_text())
        self.assertEqual((report["modelo"], report["franjas"], report["diferencias_batch"]), ("GLM_CONTEO_A", 4, 0))
        row = json.loads(output.read_text())[0]
        self.assertAlmostEqual(row["probabilidad"], 1 - math.exp(-row["recuento_esperado"]))
        (root / "historial/inicial.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "historial"):
            poisson.prepare_history(self.spark, root, panel, hours[0], [1, 2])

    def test_metadata_rejects_retrospective_weather(self):
        metadata = {"nivel": "horario", "distrito": "todos", "meteorologia": "sin meteorología",
                    "mejor_por_validacion": "GLM Poisson", "anios_entrenamiento": list(range(2019, 2025)),
                    "validacion": 2025, "umbral": 0.1, "variables": feature_spec("horario", None, None)}
        replay.check_poisson_metadata(metadata)
        metadata["meteorologia"] = "red municipal, misma hora"
        with self.assertRaisesRegex(ValueError, "sin meteorología"):
            replay.check_poisson_metadata(metadata)


if __name__ == "__main__":
    unittest.main()
