"""Comprueba las consultas de precipitación y su catálogo."""
from contextlib import closing
from pathlib import Path
import re
import unittest

import duckdb

from src.sql_reference import CONSULTAS


# ==============================================================================
# PASO 1: Probar precipitación con un panel pequeño
# QUÉ: Ejecutar SQL-05 y SQL-06 con tres categorías y una fila fuera del periodo.
# POR QUÉ: Los grupos tienen tamaños distintos y una hora puede sumar varios accidentes.
# ==============================================================================
class SqlReferenceTest(unittest.TestCase):
    def test_precipitacion_y_proporciones(self):
        with closing(duckdb.connect(":memory:")) as db:
            db.execute("""
                CREATE TABLE panel_distrito_hora AS
                SELECT * FROM (VALUES
                    (2019, 0.1, 3, 1),
                    (2025, 1.0, 0, 0),
                    (2022, 0.0, 0, 0),
                    (2022, 0.0, 0, 0),
                    (2022, 0.0, 2, 1),
                    (2025, NULL, 1, 1),
                    (2026, 8.0, 5, 1)
                ) AS filas(anio, precipitacion, num_accidentes, label)
            """)
            self.assertEqual(db.execute(CONSULTAS["SQL-05"]).fetchall(), [(2, 3, 1, 6)])
            self.assertEqual(db.execute(CONSULTAS["SQL-06"]).fetchall(), [
                ("positiva", 2, 3, 1, 0.5),
                ("cero", 3, 2, 1, 1 / 3),
                ("ausente", 1, 1, 1, 1.0),
            ])

    # QUÉ: Comparar las sentencias publicadas con las del ejecutor.
    # POR QUÉ: El catálogo debe conservar el SQL exacto que se verifica.
    def test_catalogo_reproduce_el_sql_ejecutado(self):
        catalogo = Path(__file__).resolve().parents[1] / "knowledge/sql_examples.md"
        contenido = catalogo.read_text(encoding="utf-8")
        sentencias = re.findall(r"```sql\n(.*?)\n```", contenido, re.DOTALL)
        self.assertEqual(sentencias, [sql.strip() for sql in CONSULTAS.values()])
