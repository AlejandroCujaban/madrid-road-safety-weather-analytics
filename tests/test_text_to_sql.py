"""Prueba las barreras del asistente con entradas sintéticas."""
from subprocess import TimeoutExpired
from unittest import TestCase
from unittest.mock import patch

from src.search_rag import OUTSIDE
from src.sql_reference import CONSULTAS
from src.sql_safety import MAX_ROWS, ejecutar_aislado, validar_sql
from src.text_to_sql import PRECIPITACION_PLANA, extraer_sql, responder, validar_contrato


# ==============================================================================
# PASO 1: Intentar operaciones rechazadas
# QUÉ: Enviar al validador consultas sintéticas de escritura y acceso externo.
# POR QUÉ: Deben fallar antes de abrir DuckDB, incluso dentro de otras expresiones.
# ==============================================================================
class SqlSafetyTest(TestCase):
    def test_operaciones_rechazadas(self):
        queries = [
            "DROP TABLE accidentes",
            "UPDATE accidentes SET distrito = 'X'",
            "DELETE FROM accidentes",
            "INSERT INTO accidentes SELECT * FROM accidentes",
            "CREATE TABLE copia AS SELECT * FROM accidentes",
            "COPY accidentes TO '/tmp/copia.csv'",
            "ATTACH '/tmp/otra.duckdb' AS otra",
            "LOAD httpfs",
            "SELECT count(*) FROM read_csv('/tmp/falso.csv')",
            "SELECT count(*) FROM 'https://example.invalid/falso.parquet'",
            "SELECT read_text('/tmp/falso.txt') FROM accidentes",
            "SELECT query('SELECT 1') FROM accidentes",
            "SELECT count(*) FROM accidentes; DROP TABLE accidentes",
            "SELECT count(*) FROM municipal_privada",
            "SELECT calle FROM accidentes",
            "SELECT p.hora FROM accidentes AS a",
            "SELECT main.accidentes.hora FROM accidentes",
            "WITH accidentes AS (SELECT * FROM read_parquet('/tmp/otro.parquet')) SELECT count(*) FROM accidentes",
            "SELECT (SELECT count(*) FROM read_csv('/tmp/falso.csv')) FROM accidentes",
            "SELECT count(*) FROM accidentes, panel_distrito_hora",
            "SELECT count(*) FROM accidentes UNION ALL SELECT count(*) FROM estaciones",
            "SELECT count(*) INTO copia FROM accidentes",
            "SELECT * FROM accidentes",
            "SELECT 21688 AS accidentes FROM accidentes LIMIT 1",
            "SELECT distrito FROM accidentes LIMIT 101",
            "SELECT distrito FROM accidentes OFFSET 1",
        ]
        for sql in queries:
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                validar_sql(sql)

    def test_referencias_planas_y_limite(self):
        for sql in list(CONSULTAS.values())[:5]:
            with self.subTest(sql=sql):
                self.assertIn("SELECT", validar_sql(sql))
        sql = validar_sql("SELECT a.distrito FROM accidentes a /* comentario */")
        self.assertIn(f"LIMIT {MAX_ROWS}", sql)
        self.assertNotIn("comentario", sql)
        self.assertIn("COUNT", validar_sql("SELECT count(*) FROM accidentes"))

    def test_envoltura_conserva_todo_el_sql(self):
        body = "SELECT count(*) FROM accidentes; DELETE FROM accidentes"
        with self.assertRaises(ValueError):
            validar_sql(extraer_sql(f"```sql\n{body}\n```"))
        with self.assertRaises(ValueError):
            validar_sql(extraer_sql("Explicación\n```sql\nSELECT count(*) FROM accidentes\n```"))

    def test_worker_vuelve_a_validar(self):
        with self.assertRaisesRegex(ValueError, "una sola sentencia"):
            ejecutar_aislado("SELECT 1 FROM accidentes; SELECT 1 FROM accidentes")

    @patch("src.sql_safety.subprocess.run", side_effect=TimeoutExpired("worker", 8))
    def test_worker_informa_timeout(self, run):
        with self.assertRaisesRegex(ValueError, "límite de 8 segundos"):
            ejecutar_aislado("SELECT count(*) FROM accidentes")
        self.assertEqual(run.call_args.kwargs["timeout"], 8)


# ==============================================================================
# PASO 2: Verificar estados del flujo
# QUÉ: Simular RAG y Ollama para comprobar dónde se detiene el asistente.
# POR QUÉ: Un rechazo de alcance o SQL debe impedir la ejecución sobre DuckDB.
# ==============================================================================
class FlujoTest(TestCase):
    @patch("src.text_to_sql.buscar")
    def test_fuera_de_alcance_antes_de_rag(self, buscar):
        for question in OUTSIDE:
            with self.subTest(question=question):
                answer = responder(question, None, None, None)
                self.assertEqual(answer["estado"], "fuera_de_alcance")
                self.assertIsNone(answer["resultado"])
        buscar.assert_not_called()

    @patch("src.text_to_sql.ejecutar_aislado")
    @patch("src.text_to_sql.generar_sql")
    @patch("src.text_to_sql.buscar", return_value=[])
    def test_salida_del_modelo_no_se_ejecuta_si_falla(self, _buscar, generar, ejecutar):
        question = "¿Cuántos accidentes hubo en 2025?"
        for sql, status in (
            ("DROP TABLE accidentes", "sql_rechazado"),
            ("SELECT ausente, read_text('/tmp/simulado') FROM accidentes", "sql_rechazado"),
            ("INSUFFICIENT_CONTEXT", "contexto_insuficiente"),
        ):
            generar.reset_mock()
            generar.return_value = sql
            self.assertEqual(responder(question, None, None, None)["estado"], status)
            generar.assert_called_once()
        ejecutar.assert_not_called()

    @patch("src.text_to_sql.ejecutar_aislado")
    @patch("src.text_to_sql.generar_sql")
    @patch("src.text_to_sql.buscar", return_value=[])
    def test_columna_inexistente_admite_un_solo_reintento(self, _buscar, generar, ejecutar):
        question = "¿Cómo se comparan los accidentes con y sin precipitación?"
        wrong = "SELECT hour(hora) FROM panel_distrito_hora"
        generar.side_effect = [wrong, wrong]
        result = responder(question, None, None, None)
        self.assertEqual(result["llamadas_ollama"], 2)
        self.assertEqual(generar.call_count, 2)
        self.assertIn("hora", generar.call_args.args[2]["motivo"])
        self.assertEqual(result["primer_intento"]["sql"], wrong)
        ejecutar.assert_not_called()

    @patch("src.text_to_sql.ejecutar_aislado")
    @patch("src.text_to_sql.generar_sql")
    @patch("src.text_to_sql.buscar", return_value=[])
    def test_correccion_se_valida_antes_de_ejecutar(self, _buscar, generar, ejecutar):
        question = "¿Cuántas distrito-horas tuvieron lluvia positiva?"
        wrong = "SELECT count(*) AS positivas FROM panel_distrito_hora"
        for corrected, status in (("DROP TABLE accidentes", "sql_rechazado"),
                                  (CONSULTAS["SQL-05"], "ok")):
            with self.subTest(status=status):
                generar.reset_mock(side_effect=True)
                ejecutar.reset_mock()
                generar.side_effect = [wrong, corrected]
                ejecutar.return_value = {"filas": [[1, 2, 3, 6]]}
                result = responder(question, None, None, None)
                self.assertEqual(result["estado"], status)
                self.assertEqual(generar.call_count, 2)
                if status == "ok":
                    ejecutar.assert_called_once_with(validar_sql(corrected))
                else:
                    ejecutar.assert_not_called()


# ==============================================================================
# PASO 3: Comprobar el significado de las proyecciones
# QUÉ: Cambiar alias, omitir un campo e intercambiar etiquetas del contrato.
# POR QUÉ: El SQL puede ejecutarse aunque represente un indicador distinto.
# ==============================================================================
class ContratoTest(TestCase):
    def test_alias_proporcion_y_denominador_equivalente(self):
        sql = PRECIPITACION_PLANA.replace(
            "/ count(*) AS proporcion_con_accidentes", "/ nullif(count(*), 0) AS proporcion"
        )
        self.assertEqual(validar_contrato(validar_sql(sql), "SQL-06")[-1], "proporcion_con_accidentes")

    def test_omision_de_accidentes(self):
        sql = PRECIPITACION_PLANA.replace(", sum(num_accidentes) AS accidentes", "")
        with self.assertRaisesRegex(ValueError, "Faltan campos.*accidentes"):
            validar_contrato(validar_sql(sql), "SQL-06")

    def test_alias_enganoso(self):
        for alias in ("distrito_horas_con_accidentes", "horas_sin_accidentes"):
            sql = CONSULTAS["SQL-05"].replace("AS positivas", f"AS {alias}")
            with self.subTest(alias=alias), self.assertRaisesRegex(ValueError, "El alias .* no describe"):
                validar_contrato(validar_sql(sql), "SQL-05")
