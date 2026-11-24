"""Casos sintéticos del productor, ventanas temporales y recuperación del consumidor."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyspark.sql import SparkSession

from importlib import import_module
from unittest.mock import patch

replay = import_module("05-streaming")
day_hours = replay.day_hours
from replay_stream import OBSERVED, aggregate, consolidate, hour_rows, publish, snapshot


class ReplayTest(unittest.TestCase):
    # ==========================================================================
    # PASO 1: Contrastar horas físicas, cambio de hora y límites de la fuente
    # QUÉ: Recorrer la transición de primavera en el calendario de Madrid.
    # POR QUÉ: Una jornada civil no siempre contiene 24 ventanas físicas.
    # ==========================================================================
    def test_calendar(self):
        hours = day_hours(date(2026, 3, 29))
        self.assertEqual(len(hours), 23)
        self.assertEqual(hours[-1] - hours[0], 22 * 3600)
        self.assertEqual(len(day_hours(date(2026, 3, 15))), 24)
        with self.assertRaises(ValueError):
            day_hours(date(2026, 9, 1))

    # ==========================================================================
    # PASO 2: Simular dos distritos, uno sin expedientes y otro con dos
    # QUÉ: Emitir al inicio, asignar los grupos al tiempo de evento y cerrar al final.
    # POR QUÉ: La hora anterior aporta un acumulado distinto al recuento horario.
    # ==========================================================================
    def test_closed_window(self):
        counts = [dict(cod_distrito=d, hora=3600, cierres=1, primera_llegada=7200,
                       revelacion=7200, grupos=int(n > 0), num_accidentes=n)
                  for d, n in [(1, 0), (2, 2)]]
        pred = [dict(cod_distrito=d, hora=3600, emision=3600, prediccion=0) for d in (1, 2)]
        rows = consolidate(counts, pred, {1: 3, 2: 0})
        self.assertEqual([r["acumulado"] for r in rows], [3, 2])
        self.assertEqual([r["observado"] for r in rows], [0, 1])
        pred[0]["emision"] = 7200
        with self.assertRaises(ValueError):
            consolidate(counts, pred, {1: 3, 2: 0})

    # ==========================================================================
    # PASO 3: Reanudar una agregación temporal real en el siguiente archivo
    # QUÉ: Leer dos entradas sintéticas en consultas consecutivas con un checkpoint.
    # POR QUÉ: Un reinicio debe conservar el identificador y avanzar el micro-lote.
    # ==========================================================================
    def test_checkpoint(self):
        spark = (SparkSession.builder.master("local[2]").appName("PruebaReplay")
                 .config("spark.sql.shuffle.partitions", "2").getOrCreate())
        try:
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                identities = []
                for epoch, hour in enumerate((3600, 7200)):
                    message = dict(hora=hour, cod_distrito=1, tipo="cierre", cantidad=0, llegada=hour+3600)
                    data = json.dumps(message) + "\n"
                    if epoch == 1:
                        data += json.dumps({**message, "tipo": "accidentes", "cantidad": 3}) + "\n"
                    publish(root / "in" / f"{hour}.json", data)
                    source = spark.readStream.schema(OBSERVED).json(str(root / "in"))
                    def save(batch, index):
                        rows = hour_rows(batch, [1])
                        if rows:
                            snapshot(root, "resultado", rows, index)
                    query = (aggregate(source).writeStream.outputMode("update").foreachBatch(save)
                             .option("checkpointLocation", str(root / "cp")).trigger(availableNow=True).start())
                    query.awaitTermination()
                    identities.append(query.id)
                    row = json.loads((root / "resultado" / f"{hour}.json").read_text())[0]
                    self.assertEqual((row["lote_resultado"], row["num_accidentes"]), (epoch, 3 * epoch))
                self.assertEqual(*identities)
                self.assertEqual(len(list((root / "resultado").glob("*.json"))), 2)
        finally:
            spark.stop()
