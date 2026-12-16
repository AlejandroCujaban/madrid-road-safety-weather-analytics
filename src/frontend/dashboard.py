"""Primera etapa del dashboard local: indicadores y evolución histórica."""
import argparse
from pathlib import Path
import sys

# ==============================================================================
# PASO 0: Resolver el backend al ejecutar este archivo directamente
# QUÉ: Localizar la carpeta hermana backend a partir del propio script.
# POR QUÉ: Terminal y PyCharm deben arrancar sin configurar PYTHONPATH ni el cwd.
# ==============================================================================
if __name__ == "__main__":
    project = Path(__file__).resolve().parents[2]
    for path in (project, project / "src/backend"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, dcc, html

from dashboard_district_selector import district_picker, register_district_selection
from dashboard_data import METRICS, select_daily, time_series
from dashboard_maps import concentration_layout, replay_layout, register_maps
from dashboard_weather_views import weather_layout, rain_layout, register_weather
from dashboard_prediction_views import prediction_layout, register_prediction
from dashboard_history_views import history_layout, register_history
from dashboard_assistant_views import assistant_layout, register_assistant

# Paleta acordada: azul para la serie y naranja para distinguir los puntos.
CHART_COLORS = ["#1E67C2", "#202E92", "#23157B", "#2F0360", "#37003A"]
ACCENT_COLOR = "#F28C28"


# ==============================================================================
# PASO 1: Construir filtros con los límites reales del resumen
# QUÉ: Ofrecer fechas inclusivas, distritos y granularidad temporal.
# POR QUÉ: Los controles solo deben ofrecer periodos disponibles en esta copia.
# ==============================================================================
def filter_controls(daily):
    districts = sorted(daily.distrito.unique())
    return html.Div([
        html.Div([html.Label("Periodo", htmlFor="dates"), dcc.DatePickerRange(
            id="dates", min_date_allowed=daily.fecha.min(),
            max_date_allowed=daily.fecha.max(), start_date=daily.fecha.min(),
            end_date=daily.fecha.max(), display_format="DD/MM/YYYY")]),
        html.Div([html.Label("Distritos", htmlFor="districts"), district_picker(
            "districts", [{"label": name, "value": name} for name in districts], districts)]),
        html.Div([html.Label("Agrupación", htmlFor="frequency"), dcc.Dropdown(
            id="frequency", options=[{"label": x.capitalize(), "value": x}
                                      for x in ["semanal", "mensual", "anual"]],
            value="mensual", clearable=False)], id="frequency-control"),
    ], className="filters")


# ==============================================================================
# PASO 2: Mostrar el alcance y las reglas de lectura
# QUÉ: Separar recuentos registrados, franjas y cobertura meteorológica.
# POR QUÉ: Una proporción histórica no equivale a una predicción del modelo.
# ==============================================================================
def page_layout(daily, database_quality=None):
    return html.Main([
        page_header(),
        dcc.Tabs(id='dashboard-tabs', value='overview', persistence=True, persistence_type='session',
            className='section-tabs', children=[
                dcc.Tab(label=label, value=value, className='nav-tab', selected_className='nav-tab-selected')
                for label, value in [('Resumen', 'overview'), ('Mapa por distrito', 'geography'),
                    ('Acumulación diaria', 'replay'), ('Calidad meteorológica', 'quality'),
                    ('Accidentes y lluvia', 'rain'), ('Predicción', 'prediction'),
                    ('Asistente IA', 'assistant')]]),
        html.Details([html.Summary('Filtros de la vista'), filter_controls(daily)],
                     id='view-filters', className='global-filters', open=True),
        html.Div([overview_layout(), page_notes(daily, 'overview')], id='panel-overview', role='tabpanel'),
        html.Div([concentration_layout(), page_notes(daily, 'geography')], id='panel-geography', role='tabpanel', hidden=True),
        html.Div([replay_layout(daily), history_layout(), page_notes(daily, 'replay')], id='panel-replay', role='tabpanel', hidden=True),
        html.Div(weather_layout(database_quality), id='panel-quality', role='tabpanel', hidden=True),
        html.Div([rain_layout(database_quality is not None), page_notes(daily, 'rain')], id='panel-rain', role='tabpanel', hidden=True),
        html.Div(prediction_layout(), id='panel-prediction', role='tabpanel', hidden=True),
        html.Div(assistant_layout(), id='panel-assistant', role='tabpanel', hidden=True),
    ], id='page', className='page theme-dark')


def page_header():
    return html.Header([
        html.Div([html.P('MADRID · MOVILIDAD Y METEOROLOGÍA', className='eyebrow'),
                  html.H1('Accidentes en perspectiva')]),
        html.Div([html.Label('Apariencia', htmlFor='theme'),
            dcc.RadioItems(id='theme', options=[{'label': 'Oscuro', 'value': 'dark'},
                {'label': 'Claro', 'value': 'light'}], value='dark', inline=True,
                persistence=True, persistence_type='local')], className='theme-switch'),
    ], className='compact-header')


def overview_layout():
    return html.Div([html.P(id='selection', role='status'), html.Div(id='metrics', className='metrics'),
        html.Section([html.H2('Evolución de accidentes registrados'),
            html.P('Agrupación en Filtros de la vista. Los extremos pueden representar periodos parciales.'),
            dcc.Graph(id='evolution', responsive=True, config={'displaylogo': False})], className='chart')])


def page_notes(daily, tab):
    sources = {
        'overview': 'Fuente: resumen diario del panel distrito-hora municipal, con accidentes registrados y meteorología independiente.',
        'geography': 'Fuentes: recuentos del panel horario municipal y polígonos oficiales de distritos de Madrid.',
        'replay': 'Fuentes: panel horario municipal y polígonos oficiales de distritos de Madrid.',
        'rain': 'Fuente: agregado diario de franjas distrito-hora del panel municipal, clasificadas por precipitación observada.',
    }
    criteria = {
        'overview': 'El recuento incluye accidentes asignados a un distrito y una hora. Un total municipal del asistente puede incluir registros sin distrito. Una franja sin accidente registrado cuenta como cero. Cobertura: alguna variable con medición; ausencia no significa cero lluvia. Los extremos de la serie pueden ser parciales.',
        'geography': 'Recuentos registrados, sin ajustar por población ni tráfico. Se aplican periodo, distritos, días de la semana y horas locales. La escala se recalcula por selección.',
        'replay': 'Día completo y 21 distritos con controles propios de fecha y hora. La hora mostrada está incluida en el acumulado; escala fija diaria. Mapa histórico; el contraste complementario usa salidas publicadas de Structured Streaming cuando existen para ese día.',
        'rain': 'Porcentaje = franjas con accidentes / franjas del grupo. Cero observado, ausencia e inválidos son grupos distintos. Asociación retrospectiva de la misma hora, sin interpretación causal ni predicción anticipada.',
    }
    notes = [sources[tab], f'Periodo disponible del panel: {daily.fecha.min()} a {daily.fecha.max()}.', criteria[tab]]
    if tab != 'rain':
        notes.append('Calendario Europe/Madrid: los días de cambio de hora conservan 23 o 25 horas.')
    return html.Footer(html.Details([html.Summary('Fuentes y criterios de esta vista'),
                                    *[html.P(text) for text in notes]]))


# ==============================================================================
# PASO 2A: Ofrecer solo controles que afectan a la vista activa
# QUÉ: Ocultar filtros compartidos en reproducción y agrupación fuera de Resumen.
# POR QUÉ: Un control visible debe modificar los resultados que se están viendo.
# ==============================================================================
def filter_visibility(tab):
    return tab in ('replay', 'prediction', 'streaming', 'assistant'), tab != 'overview'


# ==============================================================================
# PASO 2B: Cambiar de temática sin desmontar controles ni perder la selección
# QUÉ: Mantener los paneles montados y mostrar únicamente la pestaña activa.
# POR QUÉ: Los mapas deben reajustar su tamaño al mostrarse tras estar ocultos.
# ==============================================================================
def register_navigation(app):
    app.callback(Output('view-filters', 'hidden'), Output('frequency-control', 'hidden'),
                 Input('dashboard-tabs', 'value'))(filter_visibility)
    app.clientside_callback("""
        function(tab) {
            if (tab === 'streaming') {
                tab = 'replay';
                window.dash_clientside.set_props('dashboard-tabs', {value: 'replay'});
            }
            window.setTimeout(function() {window.dispatchEvent(new Event('resize'));}, 150);
            return [tab !== 'overview', tab !== 'geography', tab !== 'replay',
                    tab !== 'quality', tab !== 'rain', tab !== 'prediction', tab !== 'assistant'];
        }
        """, Output('panel-overview', 'hidden'), Output('panel-geography', 'hidden'),
        Output('panel-replay', 'hidden'), Output('panel-quality', 'hidden'),
        Output('panel-rain', 'hidden'), Output('panel-prediction', 'hidden'),
        Output('panel-assistant', 'hidden'),
        Input('dashboard-tabs', 'value'))


def metric_cards(selected):
    totals = selected[METRICS].sum()
    hours = totals.franjas
    proportion = f"{100 * totals.positivas / hours:.1f} %" if hours else "—"
    coverage = f"{100 * totals.medicion / hours:.1f} %" if hours else "—"
    entries = [("Accidentes registrados", f"{totals.accidentes:,.0f}"),
               ("Franjas distrito-hora", f"{hours:,.0f}"),
               ("Franjas con accidentes", proportion),
               ("Cobertura meteorológica", coverage)]
    return [html.Article([html.P(label), html.Strong(value)], className="metric")
            for label, value in entries]


# ==============================================================================
# PASO 3: Actualizar la vista sobre el agregado diario
# QUÉ: Recalcular indicadores y serie con los mismos filtros.
# POR QUÉ: Así los totales y el gráfico describen exactamente la misma selección.
# ==============================================================================
def render_selection(daily, start, end, districts, frequency, theme="dark"):
    selected = select_daily(daily, start, end, districts)
    series = time_series(selected, frequency)
    figure = go.Figure()
    if selected.empty:
        figure.add_annotation(text="Sin datos para esta selección. Revisa fechas y distritos.",
                              x=.5, y=.5, xref="paper", yref="paper", showarrow=False)
    else:
        figure.add_trace(go.Scatter(x=series.periodo.tolist(), y=series.accidentes.tolist(),
            mode="lines+markers", line={"color": CHART_COLORS[0], "width": 3},
            marker={"color": ACCENT_COLOR, "size": 7,
                    "line": {"color": "#FFFFFF", "width": 1}},
            fill="tozeroy", fillcolor="rgba(30,103,194,.08)", name="Accidentes",
            hovertemplate="%{x|%d/%m/%Y}<br>%{y:,.0f} accidentes<extra></extra>"))
    style_figure(figure, theme)
    status = (f"{len(selected.distrito.unique())} distritos · {start or '—'} a {end or '—'}"
              if not selected.empty else "Sin datos para los filtros seleccionados")
    return metric_cards(selected), figure, status


# ==============================================================================
# PASO 3B: Adaptar el gráfico al tema elegido
# QUÉ: Cambiar fondos, texto y rejilla manteniendo los colores de la serie.
# POR QUÉ: El lienzo de Plotly necesita su propio tema además del CSS de la página.
# ==============================================================================
def style_figure(figure, theme):
    dark = theme == "dark"
    surface = "#171B30" if dark else "#FFFFFF"
    grid = "#343953" if dark else "#e4e8f0"
    figure.update_layout(template="plotly_dark" if dark else "plotly_white", height=390,
        paper_bgcolor=surface, plot_bgcolor=surface, colorway=CHART_COLORS,
        font={"color": "#EEF0FA" if dark else CHART_COLORS[4]},
        hoverlabel={"bgcolor": CHART_COLORS[3], "font_color": "#FFFFFF"},
        margin={"l": 45, "r": 20, "t": 20, "b": 40},
        xaxis_title="Inicio del periodo (semana: lunes)", yaxis_title="Accidentes registrados")
    figure.update_xaxes(gridcolor=grid, zerolinecolor=grid)
    figure.update_yaxes(gridcolor=grid, zerolinecolor=grid)


# ==============================================================================
# PASO 4: Cargar una sola vez y registrar el callback
# QUÉ: Obtener los resúmenes vigentes de DuckDB al consultar la vista.
# POR QUÉ: El asistente y los indicadores comparten el mismo panel.
# ==============================================================================
def create_app(source=None):
    if source is None:
        from dashboard_database import daily_summary, quality_available

        load_daily = daily_summary
        has_quality = quality_available()
    else:
        daily_csv = pd.read_csv(source, dtype={"fecha": str})
        load_daily = lambda: daily_csv
        has_quality = None
    daily = load_daily()
    if daily.empty:
        raise ValueError("El resumen diario está vacío.")
    print(f"Resumen cargado: {len(daily)} filas; {daily.distrito.nunique()} distritos")
    app = Dash(__name__, title="Madrid · Accidentes en perspectiva")
    app.layout = page_layout(daily, has_quality)
    app.callback(Output("metrics", "children"), Output("evolution", "figure"),
        Output("selection", "children"), Input("dates", "start_date"),
        Input("dates", "end_date"), Input("districts", "value"),
        Input("frequency", "value"), Input("theme", "value"))(
            lambda start, end, districts, frequency, theme:
                render_selection(load_daily(), start, end, districts, frequency, theme))
    app.callback(Output("page", "className"), Input("theme", "value"))(
        lambda theme: "page theme-dark" if theme == "dark" else "page")
    register_navigation(app)
    register_district_selection(app)
    register_maps(app)
    if source is None:
        register_weather(app, output=None, has_quality=has_quality)
    else:
        register_weather(app)
    register_prediction(app)
    register_history(app)
    register_assistant(app)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resumen", type=Path, help="CSV de resumen alternativo para pruebas")
    parser.add_argument("--puerto", type=int, default=8050)
    args = parser.parse_args()
    create_app(args.resumen).run(host="127.0.0.1", port=args.puerto, debug=False)
