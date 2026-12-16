"""Prueba la interfaz del asistente mediante los callbacks HTTP de Dash."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from dashboard import create_app
from dashboard_assistant_views import ask_assistant, assistant_examples


# ==============================================================================
# PASO 1: Enviar al servidor los eventos del formulario
# QUÉ: Usar un resumen sintético y simular únicamente las dependencias externas.
# POR QUÉ: Las comprobaciones de interfaz deben funcionar sin modelos ni Ollama.
# ==============================================================================
class DashboardAssistantTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / 'daily.csv'
        self.source.write_text('fecha,distrito,franjas,accidentes,positivas,medicion\n'
                          '2025-01-01,Centro,24,1,1,20\n', encoding='utf-8')
        self.app = create_app(self.source)
        self.client = self.app.server.test_client()

    def post(self, key, inputs, states=()):
        outputs = self.app.callback_map[key]['output']
        single = not isinstance(outputs, list)
        outputs = [outputs] if single else outputs
        spec = [{'id': op.component_id, 'property': op.component_property} for op in outputs]
        response = self.client.post('/_dash-update-component', json={
            'output': key, 'outputs': spec[0] if single else spec,
            'inputs': [dict(id=i, property=p, value=v) for i, p, v in inputs],
            'state': [dict(id=i, property=p, value=v) for i, p, v in states],
            'changedPropIds': [f'{inputs[0][0]}.{inputs[0][1]}'],
        })
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()['response']

    def consult(self, question):
        key = next(k for k in self.app.callback_map if 'assistant-result.children' in k)
        return self.post(key, [('assistant-run', 'n_clicks', 1)], [('assistant-question', 'value', question)])

    @patch('dashboard_assistant_views.assistant_model')
    @patch('dashboard_prediction.prediction_resources')
    @patch('src.text_to_sql.generar_sql')
    def test_arranque_y_ejemplo_sin_inferencia(self, generate, spark, model):
        create_app(self.source)
        for path in ('/', '/_dash-layout', '/_dash-dependencies', '/assets/dashboard.css',
                     '/assets/dashboard_resize.js'):
            self.assertEqual(self.client.get(path).status_code, 200)
        examples = assistant_examples()
        self.assertEqual(len(examples), 6)
        result = self.post('assistant-question.value', [('assistant-examples', 'value', examples[0])])
        self.assertEqual(result['assistant-question']['value'], examples[0])
        for resource in (generate, spark, model):
            resource.assert_not_called()

    @patch('dashboard_assistant_views.assistant_model')
    def test_vacia_y_no_soportada(self, model):
        for question, message in [('', 'Escribe una pregunta'), ('¿Qué barrio tuvo más accidentes?',
                                                                'Pregunta no soportada')]:
            with self.subTest(question=question):
                result = self.consult(question)
                self.assertIn(message, str(result['assistant-result']))
        model.assert_not_called()

    @patch('dashboard_assistant_views.ask_assistant')
    def test_resultado_y_detalles(self, ask):
        ask.return_value = {
            'estado': 'ok', 'sql': 'SELECT original', 'sql_validado': 'SELECT validado',
            'resultado': {'columnas': ['anio', 'accidentes'], 'filas': [[2024, 20698], [2025, 21688]]},
            'documentos': [{'id': 'SQL-04', 'encabezado': 'Evolución anual',
                            'documento': 'knowledge/sql_examples.md', 'similitud': 0.88}],
            'segundos': 2.45, 'primer_intento': {'sql': 'SELECT inicial'},
        }
        result = self.consult('¿Cómo evolucionaron los accidentes?')
        self.assertIn('Table', str(result['assistant-result']))
        self.assertIn('21688', str(result['assistant-result']))
        details = str(result['assistant-details'])
        for text in ('SELECT original', 'SELECT validado', 'SQL-04', 'Reintento: Sí', '2.45 s'):
            self.assertIn(text, details)
        self.assertFalse(result['assistant-technical']['hidden'])
        ask.assert_called_once()

    @patch('dashboard_assistant_views.assistant_model')
    @patch('src.search_rag.cargar_indice')
    @patch('src.text_to_sql.buscar', return_value=[])
    @patch('src.text_to_sql.generar_sql')
    def test_mensajes_de_ollama(self, generate, _rag, index, _model):
        index.return_value = (None, [])
        for error, message in [('Ollama no está disponible.', 'Ollama no está disponible'),
                               ('Ollama devolvió HTTP 404.', 'Ollama no encuentra qwen2.5-coder:3b'),
                               ('Ollama no respondió en 120 segundos.', '120 segundos')]:
            with self.subTest(error=error):
                generate.side_effect = ValueError(error)
                result = self.consult(assistant_examples()[0])
                self.assertIn(message, str(result['assistant-result']))

    @patch('dashboard_assistant_views.assistant_model')
    @patch('src.search_rag.cargar_indice', side_effect=ValueError('índice desactualizado'))
    def test_indice_no_disponible(self, _index, model):
        result = ask_assistant(assistant_examples()[0])
        self.assertIn('FAISS', result['error'])
        model.assert_not_called()
