"""Vista Dash para consultar el asistente municipal existente."""
from functools import lru_cache
import logging
from threading import Lock

from dash import Input, Output, State, dcc, html

from src.build_rag_index import KNOWLEDGE, separar_secciones
from src.search_rag import casos_evaluacion

LOGGER = logging.getLogger(__name__)
MODEL_LOCK = Lock()


# ==============================================================================
# PASO 1: Presentar la consulta y los ejemplos verificados
# QUÉ: Copiar la pregunta elegida al formulario y separar el botón de envío.
# POR QUÉ: Abrir la pestaña o elegir un ejemplo no debe lanzar una consulta.
# ==============================================================================
def assistant_examples():
    try:
        sections = separar_secciones((KNOWLEDGE / 'sql_examples.md').read_text(encoding='utf-8'))
        fragments = [{'id': section.split()[1], 'texto': section}
                     for section in sections if section.startswith('## SQL-')]
        questions = casos_evaluacion(fragments)
        return [question for _, question in questions[::3]]
    except (OSError, ValueError):
        LOGGER.warning('No se pudieron cargar las preguntas de ejemplo del asistente.')
        return []


def assistant_layout():
    examples = assistant_examples()
    return html.Section([
        html.H2('Asistente IA'),
        html.P('Consulta accidentes registrados y precipitación en Madrid. Los resultados proceden de DuckDB.'),
        html.Label('Preguntas de ejemplo', htmlFor='assistant-examples'),
        dcc.Dropdown(id='assistant-examples', options=examples, placeholder='Elige una pregunta'),
        html.Label('Tu pregunta', htmlFor='assistant-question'),
        dcc.Textarea(id='assistant-question', maxLength=500, placeholder='Escribe una pregunta en español'),
        html.Button('Consultar', id='assistant-run', type='button'),
        html.P('Consultando DuckDB con el asistente…', id='assistant-busy', role='status', hidden=True),
        dcc.Loading(html.Div(id='assistant-result', role='status'), type='circle'),
        html.Details([html.Summary('Detalles técnicos'), html.Div(id='assistant-details')],
                     id='assistant-technical', hidden=True),
    ], className='chart assistant-view')


# ==============================================================================
# PASO 2: Reutilizar la búsqueda y ejecución de terminal
# QUÉ: Verificar el índice al consultar y cargar el modelo local una sola vez.
# POR QUÉ: El arranque del dashboard debe seguir siendo independiente del asistente.
# ==============================================================================
@lru_cache(maxsize=1)
def assistant_model():
    from src.build_rag_index import cargar_modelo

    return cargar_modelo(local=True)


def ask_assistant(question):
    from src.search_rag import cargar_indice
    from src.text_to_sql import comprobar_alcance, responder

    try:
        comprobar_alcance(question)
    except ValueError:
        return responder(question, None, None, None)
    try:
        index, chunks = cargar_indice()
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError) as error:
        LOGGER.warning('Índice del asistente no disponible: %s', error)
        return {'estado': 'error_rag', 'error': 'El índice FAISS falta, está desactualizado o no se puede leer. '
                                               'Comprueba los artefactos locales con la guía de ejecución.'}
    try:
        with MODEL_LOCK:
            model = assistant_model()
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        LOGGER.warning('Modelo de embeddings no disponible: %s', error)
        return {'estado': 'error_recursos', 'error': 'No se pudo cargar el modelo local de embeddings. '
                                                    'Comprueba la caché del asistente.'}
    return responder(question, model, index, chunks)


# ==============================================================================
# PASO 3: Mostrar filas reales y diagnósticos acotados
# QUÉ: Representar el resultado y los metadatos devueltos por el asistente.
# POR QUÉ: Una consulta rechazada o sin filas necesita un estado explícito.
# ==============================================================================
def result_message(answer):
    state = answer['estado']
    error = answer.get('error', '')
    if state == 'error_ollama' and 'HTTP 404' in error:
        return 'Ollama no encuentra qwen2.5-coder:3b. Comprueba los modelos con ollama list.'
    if state == 'error_duckdb' and '8 segundos' in error:
        return 'La consulta superó el tiempo de ejecución de DuckDB.'
    return {
        'fuera_de_alcance': f'Pregunta no soportada. {error}',
        'contexto_insuficiente': 'La documentación disponible no permite responder esta pregunta.',
        'sql_rechazado': 'La consulta generada fue rechazada por la validación SQL.',
        'contrato_incumplido': 'La consulta generada no devuelve todos los indicadores requeridos.',
        'error_duckdb': 'No se pudo ejecutar la consulta en DuckDB.',
        'error_rag': error if error.startswith('El índice FAISS') else 'No se pudo recuperar el contexto de la pregunta.',
        'error_recursos': error,
    }.get(state, error or 'El asistente no pudo completar la consulta.')


def display_cell(value):
    return 'Sin dato' if value is None else str(value)


def assistant_result(answer):
    if answer['estado'] != 'ok':
        return html.P(result_message(answer))
    columns, rows = answer['resultado']['columnas'], answer['resultado']['filas']
    if not rows:
        return html.P('La consulta no devolvió filas.')
    if len(rows) == len(columns) == 1:
        return html.P([columns[0], ' · ', html.Strong(display_cell(rows[0][0]))])
    return html.Div(html.Table([
        html.Thead(html.Tr([html.Th(name, scope='col') for name in columns])),
        html.Tbody([html.Tr([html.Td(display_cell(value)) for value in row]) for row in rows]),
    ]), className='table-scroll')


def assistant_details(answer):
    status = {
        'ok': 'Validación SQL y contrato superados',
        'sql_rechazado': 'SQL rechazado',
        'contrato_incumplido': 'Contrato de salida incumplido',
        'error_duckdb': 'SQL validado, ejecución fallida',
    }.get(answer['estado'], 'Sin consulta ejecutada')
    details = [html.P(status), html.P('Reintento: ' + ('Sí' if answer.get('primer_intento') else 'No'))]
    if answer.get('segundos') is not None:
        details.append(html.P(f'Tiempo de ejecución · {answer["segundos"]:.2f} s'))
    for key, title in [('sql', 'SQL generado'), ('sql_validado', 'SQL validado')]:
        if answer.get(key) and (key != 'sql_validado' or answer['estado'] != 'sql_rechazado'):
            details.extend([html.H4(title), html.Pre(answer[key])])
    if answer.get('documentos'):
        details.extend([html.H4('Documentos recuperados'), html.Ul([
            html.Li(f'{doc["id"]} · {doc["encabezado"]} · {doc["documento"]} · {doc["similitud"]:.3f}')
            for doc in answer['documentos']
        ])])
    initial = answer.get('primer_intento')
    if initial:
        details.extend([html.H4('Primer intento'), html.Pre(initial.get('sql') or '')])
    return details


# ==============================================================================
# PASO 4: Registrar callbacks separados para elegir y consultar
# QUÉ: Usar el feedback nativo de Dash mientras se ejecuta una petición síncrona.
# POR QUÉ: El botón bloqueado evita reenvíos accidentales desde la pestaña.
# ==============================================================================
def register_assistant(app):
    app.callback(Output('assistant-question', 'value'), Input('assistant-examples', 'value'),
                 prevent_initial_call=True)(lambda question: question or '')

    @app.callback(Output('assistant-result', 'children'), Output('assistant-details', 'children'),
                  Output('assistant-technical', 'hidden'), Input('assistant-run', 'n_clicks'),
                  State('assistant-question', 'value'), prevent_initial_call=True,
                  running=[(Output('assistant-run', 'disabled'), True, False),
                           (Output('assistant-busy', 'hidden'), False, True)])
    def consult(_clicks, question):
        if not isinstance(question, str) or not question.strip():
            return html.P('Escribe una pregunta antes de consultar.'), [], True
        answer = ask_assistant(question)
        return assistant_result(answer), assistant_details(answer), False
