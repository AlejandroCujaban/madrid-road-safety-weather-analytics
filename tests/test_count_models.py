"""Comprueba los modelos de recuento con paneles sintéticos pequeños."""
import json
import math
import unittest
from datetime import date, datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

from count_calendar import easter, holidays
from count_panels import daily_counts, daily_history, hourly_history
from count_training import binary_scores, count_metrics, team_threshold
from count_weather import daily_rain_flags, shift_days, shift_hours, to_number
from training_comparison import MODELS, report_rows


class CountModelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[1]").appName("PruebaConteo")
                     .config("spark.sql.session.timeZone", "Europe/Madrid")
                     .config("spark.sql.shuffle.partitions", "1").getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    # ==========================================================================
    # PASO 1: Un panel horario sintético de dos distritos y 40 días
    # QUÉ: Un accidente en el distrito 1 cada día a las 10:00, ninguno en el 2.
    # POR QUÉ: Con recuentos conocidos se puede verificar cada historial a mano.
    # ==========================================================================
    def make_panel(self, days=40):
        start = datetime(2019, 1, 1)
        rows = []
        for district in (1, 2):
            for h in range(days * 24):
                moment = start + timedelta(hours=h)
                count = 1 if district == 1 and moment.hour == 10 else 0
                rows.append((district, moment, moment.hour, moment.isoweekday(), moment.month, moment.year,
                             float(count), int(count > 0), moment.date()))
        schema = ("cod_distrito int, fecha_hora timestamp, hora int, dia_semana int, mes int, anio int, "
                  "accidentes double, label int, fecha date")
        return self.spark.createDataFrame(rows, schema)

    def test_easter_and_holidays(self):
        self.assertEqual(easter(2026), date(2026, 4, 5))
        days = holidays(range(2026, 2027))
        self.assertIn(date(2026, 4, 2), days)
        self.assertIn(date(2026, 11, 9), days)

    def test_daily_history_uses_only_previous_days(self):
        panel = self.make_panel()
        # daily_counts exige 21 distritos; aquí se agrega a mano con la misma lógica.
        daily = panel.groupBy("cod_distrito", "fecha").agg(F.sum("accidentes").alias("accidentes"))
        history = daily_history(daily).filter(F.col("cod_distrito") == 1).orderBy("fecha").first()
        self.assertEqual(history.lag_1, 1.0)
        self.assertEqual(history.media_28, 1.0)
        self.assertAlmostEqual(history.ciudad_media_7, 1.0 / 21)

    def test_hourly_lags_follow_absolute_time(self):
        history = hourly_history(self.make_panel())
        row = history.filter((F.col("cod_distrito") == 1) & (F.col("hora") == 11)).orderBy("fecha_hora").first()
        self.assertEqual(row.lag_1h, 1.0)
        self.assertEqual(row.lag_24h, 0.0)
        self.assertEqual(row.media_28d_hora, 0.0)

    def test_daily_counts_rejects_incomplete_grid(self):
        with self.assertRaises(ValueError):
            daily_counts(self.make_panel(days=2))

    # ==========================================================================
    # PASO 2: Métricas de recuento y conversión a probabilidad
    # QUÉ: Devianza cero si la predicción es exacta y P(≥1) = 1 − e^(−λ).
    # POR QUÉ: Son las dos cuentas en las que se basa la comparación con el equipo.
    # ==========================================================================
    def test_count_metrics_and_probability(self):
        rows = [(1, datetime(2025, 1, 1, h), date(2025, 1, 1), float(y), float(y), int(y > 0))
                for h, y in enumerate([0, 1, 2, 0])]
        pred = self.spark.createDataFrame(rows, "cod_distrito int, fecha_hora timestamp, fecha date, "
                                                "accidentes double, prediccion double, label int")
        scores = count_metrics(pred, "hora", "fecha_hora")
        self.assertEqual(scores["mae_distrito_hora"], 0.0)
        self.assertAlmostEqual(scores["mae_distrito_dia"], 0.0)
        binary = binary_scores(pred.withColumn("prediccion", F.lit(0.5)), 0.3)
        p = 1 - math.exp(-0.5)
        self.assertAlmostEqual(binary["brier"], (2 * p ** 2 + 2 * (1 - p) ** 2) / 4)
        self.assertEqual(sum(binary["matriz_confusion"].values()), 4)

    def test_threshold_uses_all_training_years(self):
        panel = self.make_panel()
        self.assertAlmostEqual(team_threshold(panel), 1 / 48)

    # ==========================================================================
    # PASO 3: Marcas de lluvia y desfases
    # QUÉ: Un día sin dato no es lluvioso, y el desfase mueve los valores un día u hora.
    # POR QUÉ: Confundir ausencia con cero, o el mismo día con el anterior, cambia
    # la conclusión del experimento meteorológico.
    # ==========================================================================
    def test_daily_rain_flags_and_shift(self):
        rain = self.spark.createDataFrame([(date(2019, 1, 1), 5.0), (date(2019, 1, 3), 0.0)],
                                          "fecha date, precipitacion_mm double")
        flags = daily_rain_flags(rain, self.spark, date(2019, 1, 1), date(2019, 1, 3)).orderBy("fecha").collect()
        self.assertEqual([r.lluvia for r in flags], [1, 0, 0])
        self.assertEqual([r.meteo_disponible for r in flags], [1, 0, 1])
        self.assertEqual(flags[2].dias_desde_lluvia, 2.0)
        frame = daily_rain_flags(rain, self.spark, date(2019, 1, 1), date(2019, 1, 3))
        cols = ["precipitacion_mm", "lluvia", "lluvia_tras_seca", "dias_desde_lluvia", "meteo_disponible"]
        shifted = shift_days(frame, cols, 1).orderBy("fecha").collect()
        self.assertEqual(shifted[1].precipitacion_mm, 5.0)

    def test_hourly_shift_takes_previous_absolute_hour(self):
        rows = [(1, datetime(2025, 1, 1, h), float(h), 1, 0, 0.0, 1, float(h), float(h), float(h), float(h))
                for h in range(3)]
        frame = self.spark.createDataFrame(rows, "cod_distrito int, fecha_hora timestamp, precipitacion_mm double, "
                                                 "lluvia int, lluvia_tras_seca int, horas_desde_lluvia double, "
                                                 "meteo_disponible int, lluvia_3h double, temperatura double, "
                                                 "viento double, humedad double")
        shifted = shift_hours(frame, 1).orderBy("fecha_hora").collect()
        self.assertEqual(shifted[0].meteo_disponible, 0)
        self.assertEqual(shifted[2].temperatura, 1.0)

    def test_spreadsheet_errors_become_null(self):
        frame = self.spark.createDataFrame([("444913",), ("12,5",), ("#¡VALOR!",)], "x string")
        values = [r.v for r in frame.select(to_number("x").alias("v")).collect()]
        self.assertEqual(values, [444913.0, 12.5, None])

    # ==========================================================================
    # PASO 4: Registro en la tabla comparativa
    # QUÉ: Un informe horario con modelos_conteo produce una fila por modelo.
    # POR QUÉ: Los recuentos diarios no deben entrar en el podio de PR-AUC.
    # ==========================================================================
    def test_report_rows_for_count_models(self):
        self.assertIn("GLM_CONTEO_A", MODELS)
        scores = {"pr_auc": 0.2, "brier": 0.09, "precision": 0.1, "recall": 0.5, "f1": 0.2,
                  "matriz_confusion": {"tn": 5, "fp": 3, "fn": 1, "tp": 1}}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "metricas.json"
            report = {"panel": "panel", "entrenamiento": [2019, 2024], "validacion": 2025, "umbral": 0.1,
                      "nivel": "horario", "modelos_conteo": {"GLM_CONTEO_A": scores}}
            path.write_text(json.dumps(report))
            rows = report_rows(path, Path(tmp))
            self.assertEqual([(r["modelo"], r["paso"], r["horas_validacion"]) for r in rows],
                             [("GLM_CONTEO_A", "03.6", 10)])
            daily = {k: v for k, v in report.items() if k != "modelos_conteo"} | {"nivel": "diario"}
            path.write_text(json.dumps(daily))
            self.assertEqual(report_rows(path, Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
