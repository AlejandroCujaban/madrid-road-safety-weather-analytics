"""Genera un informe Plotly autocontenido de accidentes y franjas horarias por distrito."""

from html import escape
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

ROOT = Path(__file__).resolve().parents[1]
ACCIDENTS = ROOT / "data/processed/01-accidentes_meteorologia_ordenado.csv"
PANEL = ROOT / "data/processed/02-panel_distrito_hora.csv"
OUTPUT = ROOT / "reports/eda/eda_v2.html"
WEATHER = {
    "temperatura": "Temperatura (°C)",
    "precipitacion": "Precipitación (mm)",
    "humedad_relativa": "Humedad relativa (%)",
    "velocidad_viento": "Velocidad del viento (m/s)",
    "direccion_viento": "Dirección del viento (°)",
    "presion_barometrica": "Presión (mbar)",
    "radiacion_solar": "Radiación solar (W/m²)",
}
CLASS_NAMES = ["Sin accidentes", "Con accidentes"]
DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
GROUPS = {
    "annual": ["anio"], "monthly": ["periodo"], "month": ["mes"],
    "weekday": ["dia_semana"], "hour": ["hora_del_dia"], "district": ["distrito"],
    "district_year": ["distrito", "anio"], "heatmap": ["dia_semana", "hora_del_dia"],
    "class": ["label"],
}
BINS = {
    "temperatura": np.arange(-10, 51, 5),
    "humedad_relativa": np.arange(0, 101, 10),
    "velocidad_viento": np.arange(0, 11),
}
RAIN = ["Sin medición", "0 mm", "Más de 0 mm", "Valor negativo"]


# ==============================================================================
# PASO 1: Leer el esquema y normalizar las mediciones
# QUÉ: Comprobar columnas y cargar solo las necesarias, por bloques de filas.
# POR QUÉ: Evitamos cargar el panel completo y conservamos los ceros observados.
# ==============================================================================
def read_blocks(path, fields):
    columns = pd.read_csv(path, sep=";", nrows=0).columns
    required = [*fields, *WEATHER]
    missing = set(required) - set(columns)
    if missing:
        raise ValueError(f"{path.name}: faltan columnas {', '.join(sorted(missing))}")
    print(f"{path.relative_to(ROOT)} · {len(columns)} columnas: {', '.join(columns)}", flush=True)
    blocks = pd.read_csv(path, sep=";", usecols=required, chunksize=150_000)
    return len(columns), blocks


def measurements(block):
    numeric = block[list(WEATHER)].apply(pd.to_numeric, errors="coerce")
    return numeric.where(np.isfinite(numeric))


# ==============================================================================
# PASO 2: Perfilar el CSV integrado
# QUÉ: Contar filas, distritos, periodo y disponibilidad meteorológica.
# POR QUÉ: Este CSV resume expedientes; el panel aporta denominadores horarios.
# ==============================================================================
def accident_summary():
    columns, blocks = read_blocks(ACCIDENTS, ["fecha_accidente", "cod_distrito"])
    summary = dict(rows=0, columns=columns, weather=0, unassigned=0)
    districts, starts, ends = set(), [], []
    for block in blocks:
        dates = pd.to_datetime(block.fecha_accidente, format="%Y-%m-%d", errors="raise")
        if dates.isna().any():
            raise ValueError("El CSV integrado contiene fechas ausentes.")
        summary["rows"] += len(block)
        summary["weather"] += int(measurements(block).notna().any(axis=1).sum())
        summary["unassigned"] += int(block.cod_distrito.isna().sum())
        districts.update(block.cod_distrito.dropna().unique())
        if len(block):
            starts.append(dates.min().date())
            ends.append(dates.max().date())
    if not starts:
        raise ValueError("El CSV integrado está vacío.")
    return dict(summary, start=min(starts), end=max(ends), districts=len(districts))


# ==============================================================================
# PASO 3: Preparar los denominadores y el calendario
# QUÉ: Registrar una franja horaria por fila, validar su etiqueta y calcular su mes local.
# POR QUÉ: La proporción positiva usa todas las franjas horarias del grupo como base.
# ==============================================================================
def panel_fields(block, weather):
    accidents = block.num_accidentes
    invalid = accidents.isna() | (accidents < 0) | (accidents % 1 != 0)
    if invalid.any() or not block.label.eq(accidents.gt(0).astype(int)).all():
        raise ValueError("Hay recuentos o etiquetas inconsistentes en el panel.")
    local_time = pd.to_datetime(block.fecha_hora, utc=True, errors="raise")
    local_time = local_time.dt.tz_convert("Europe/Madrid")
    if local_time.isna().any() or block.distrito.isna().any():
        raise ValueError("Hay franjas horarias sin fecha o distrito.")
    facts = block[["anio", "mes", "dia_semana", "hora_del_dia", "distrito", "label"]].copy()
    facts["periodo"] = local_time.dt.strftime("%Y-%m")
    facts["franjas"] = 1
    facts["accidentes"] = accidents
    facts["positivas"] = block.label
    facts["medicion"] = weather.notna().any(axis=1)
    return facts, local_time


# ==============================================================================
# PASO 4: Resumir distribuciones y precipitación
# QUÉ: Contar intervalos comunes por clase y separar los estados de precipitación.
# POR QUÉ: Comparamos distribuciones sin enviar observaciones individuales.
# ==============================================================================
def weather_distribution(weather, labels):
    distributions = {}
    for label in range(2):
        values = weather.loc[labels.eq(label)]
        rain = values.precipitacion
        distributions[(label, "precipitacion")] = np.array([
            rain.isna().sum(), rain.eq(0).sum(), rain.gt(0).sum(), rain.lt(0).sum(),
        ])
        for name, edges in BINS.items():
            measured = values[name].dropna().to_numpy()
            counts, _ = np.histogram(measured, bins=edges)
            distributions[(label, name)] = np.r_[
                (measured < edges[0]).sum(), counts, (measured > edges[-1]).sum(),
            ]
    return distributions


# ==============================================================================
# PASO 5: Agregar en una sola lectura por bloques
# QUÉ: Acumular recuentos, cobertura y distribuciones del panel.
# POR QUÉ: Solo se retienen resultados pequeños entre bloques de entrada.
# ==============================================================================
def panel_summary():
    fields = ["fecha_hora", "distrito", "anio", "mes", "dia_semana", "hora_del_dia",
              "num_accidentes", "label"]
    columns, blocks = read_blocks(PANEL, fields)
    groups = {name: [] for name in GROUPS}
    distributions, absent = {}, pd.Series(0, index=list(WEATHER))
    starts, ends = [], []
    metrics = ["franjas", "accidentes", "positivas", "medicion"]
    for block in blocks:
        if block.empty:
            continue
        weather = measurements(block)
        facts, local_time = panel_fields(block, weather)
        starts.append(local_time.min())
        ends.append(local_time.max())
        absent += weather.isna().sum()
        for name, keys in GROUPS.items():
            groups[name].append(facts.groupby(keys)[metrics].sum())
        for key, counts in weather_distribution(weather, facts.label).items():
            distributions[key] = distributions.get(key, 0) + counts
    if not starts:
        raise ValueError("El panel está vacío.")
    for name, keys in GROUPS.items():
        group = pd.concat(groups[name]).groupby(level=keys).sum().reset_index()
        group["positivos_pct"] = 100 * group.positivas / group.franjas
        group["cobertura_pct"] = 100 * group.medicion / group.franjas
        groups[name] = group
    summary = dict(columns=columns, start=min(starts), end=max(ends), absent=absent)
    summary.update(groups["annual"][metrics].sum().to_dict(), districts=len(groups["district"]))
    return summary, groups, distributions


# ==============================================================================
# PASO 6: Conciliar fuentes y denominadores
# QUÉ: Comparar totales por agrupación y comprobar los estados meteorológicos.
# POR QUÉ: Un recuento duplicado o un denominador incompleto no debe publicarse.
# ==============================================================================
def verify_results(accidents, panel, groups, distributions):
    if accidents["rows"] - accidents["unassigned"] != panel["accidentes"]:
        raise ValueError("Los accidentes del panel no concilian con el CSV integrado.")
    for name, group in groups.items():
        for metric in ("franjas", "accidentes", "positivas", "medicion"):
            if group[metric].sum() != panel[metric]:
                raise ValueError(f"La agrupación {name} no concilia para {metric}.")
    classes = groups["class"].set_index("label").reindex([0, 1], fill_value=0)
    for label in range(2):
        if distributions[(label, "precipitacion")].sum() != classes.loc[label, "franjas"]:
            raise ValueError(f"Los estados de precipitación no concilian para label={label}.")
    for name in WEATHER:
        if not 0 <= panel["absent"][name] <= panel["franjas"]:
            raise ValueError(f"El recuento de ausencias no es válido para {name}.")
    for name in BINS:
        count = sum(distributions[(label, name)].sum() for label in range(2))
        if count + panel["absent"][name] != panel["franjas"]:
            raise ValueError(f"La distribución no concilia para {name}.")


# ==============================================================================
# PASO 7: Dar formato a gráficos y texto de resumen
# QUÉ: Usar un estilo común y mostrar cada fuente junto a su denominador.
# POR QUÉ: El mismo porcentaje puede describir expedientes o franjas horarias.
# ==============================================================================
def number(value):
    return f"{value:,}".replace(",", ".")


def percent(numerator, denominator):
    return f"{100 * numerator / denominator:.2f}".replace(".", ",") + " %"


def chart(fig, title, description, source="Panel distrito-hora"):
    fig.update_layout(template="plotly_white", margin=dict(l=52, r=26, t=24, b=58),
                      font=dict(family="system-ui, sans-serif", color="#173044"), height=fig.layout.height or 345)
    plot = fig.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})
    return (f'<article><h3>{title}</h3><p>{description}</p>{plot}'
            f'<p class="source">Fuente · {source}</p></article>')


def summary_html(accidents, panel):
    covered_accidents = percent(accidents["weather"], accidents["rows"])
    covered_panel = percent(panel["medicion"], panel["franjas"])
    headers = ["Dataset", "Registros", "Columnas", "Periodo local", "Distritos", "Con meteorología"]
    rows = [
        [ACCIDENTS.name, number(accidents["rows"]), accidents["columns"],
         f'{accidents["start"]} a {accidents["end"]}', accidents["districts"], covered_accidents],
        [PANEL.name, number(panel["franjas"]), panel["columns"],
         f'{panel["start"]:%Y-%m-%d %H:%M} a {panel["end"]:%Y-%m-%d %H:%M}',
         panel["districts"], covered_panel],
    ]
    header = "".join(f"<th>{escape(label)}</th>" for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>"
                   for row in rows)
    positives = panel["positivas"]
    negatives = panel["franjas"] - positives
    return (f'<div class="table"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'
            f'<p><strong>{number(positives)}</strong> franjas horarias con accidentes '
            f'({percent(positives, panel["franjas"])}) y <strong>{number(negatives)}</strong> sin accidentes '
            f'({percent(negatives, panel["franjas"])}). El panel suma {number(panel["accidentes"])} '
            f'accidentes. Quedan fuera {number(accidents["unassigned"])} expedientes sin distrito.</p>')


# ==============================================================================
# PASO 8: Mostrar evolución temporal y patrones distritales
# QUÉ: Graficar recuentos y porcentajes normalizados por la cuadrícula.
# POR QUÉ: Los conteos responden cuánto ocurrió; los porcentajes indican frecuencia.
# ==============================================================================
def time_charts(groups):
    charts = []
    configurations = [
        ("annual", "anio", "Año", "Accidentes por año", "2026 contiene enero–agosto."),
        ("month", "mes", "Mes", "Accidentes por mes del año",
         "Suma de todos los años. Septiembre–diciembre tienen un año menos de datos."),
        ("weekday", "dia_semana", "Día", "Accidentes por día de la semana", "Calendario de Madrid."),
        ("hour", "hora_del_dia", "Hora local", "Accidentes por hora", "Hora de inicio de cada franja horaria."),
    ]
    for key, x, axis, title, note in configurations:
        data = groups[key].copy()
        if key == "month":
            data[x] = data[x].map(dict(enumerate(MONTHS, 1)))
        if key == "weekday":
            data[x] = data[x].map(dict(enumerate(DAYS, 1)))
        fig = px.bar(data, x=x, y="accidentes", labels={x: axis, "accidentes": "Accidentes"},
                     color_discrete_sequence=["#087e78"])
        charts.append(chart(fig, title, note))
    fig = px.line(groups["monthly"], x="periodo", y="accidentes", markers=True,
                  labels={"periodo": "Mes local", "accidentes": "Accidentes"})
    charts.insert(2, chart(fig, "Evolución mensual", "Cada punto suma los accidentes de un mes calendario."))
    return charts


def rate_bar(data, key, x_label, metric, y_label):
    return px.bar(data, x=key, y=metric, hover_data=["franjas"],
                  labels={key: x_label, metric: y_label, "franjas": "Franjas horarias del grupo"})


def district_charts(groups):
    district = groups["district"].sort_values("accidentes", ascending=False)
    fig = px.bar(district, x="distrito", y="accidentes",
                 labels={"distrito": "Distrito", "accidentes": "Accidentes"})
    counts = chart(fig, "Accidentes por distrito", "Una franja horaria puede aportar varios accidentes.")
    yearly = groups["district_year"]
    matrix = yearly.pivot(index="distrito", columns="anio", values="positivos_pct")
    fig = px.imshow(matrix, aspect="auto", color_continuous_scale="Teal",
                    labels={"x": "Año", "y": "Distrito", "color": "% positivas"})
    fig.update_layout(height=480)
    changes = chart(fig, "Comparación de distritos por año",
                    "Porcentaje de franjas horarias positivas sobre las franjas horarias de cada distrito-año. 2026 es parcial.")
    clock = groups["heatmap"].pivot(index="dia_semana", columns="hora_del_dia", values="positivos_pct")
    clock = clock.rename(index=dict(enumerate(DAYS, 1)))
    fig = px.imshow(clock, aspect="auto", color_continuous_scale="Teal",
                    labels={"x": "Hora local", "y": "Día", "color": "% positivas"})
    heatmap = chart(fig, "Día de la semana y hora",
                    "Cada celda divide las franjas horarias positivas por todas las franjas horarias del mismo día y hora.")
    return [counts, changes, heatmap]


# ==============================================================================
# PASO 9: Comparar la meteorología entre clases
# QUÉ: Presentar distribuciones relativas y separar explícitamente la lluvia.
# POR QUÉ: Las dos clases tienen tamaños distintos y la ausencia cambia la base.
# ==============================================================================
def comparison_chart(distributions, name, categories, title, note):
    fig = go.Figure()
    for label, (class_name, color) in enumerate(zip(CLASS_NAMES, ["#087e78", "#97501d"])):
        counts = distributions[(label, name)]
        total = int(counts.sum())
        share = counts * 100 / total if total else [None] * len(categories)
        hover = "%{x}<br>%{y:.2f} %<br>%{customdata:,} franjas"
        fig.add_bar(x=categories, y=share, name=f"{class_name} (n={number(total)})",
                    marker_color=color, customdata=counts, hovertemplate=hover)
    fig.update_layout(barmode="group", xaxis_title=WEATHER[name], yaxis_title="Franjas horarias de la clase (%)",
                      legend=dict(orientation="h", y=1.10), xaxis_tickangle=-25)
    return chart(fig, title, note)


def weather_charts(distributions):
    charts = []
    note = ("Porcentaje entre las franjas horarias con medición de cada clase. Intervalos comunes a ambas clases. "
            "Los extremos se agrupan en los intervalos exteriores.")
    for name, edges in BINS.items():
        intervals = [f"< {edges[0]}"]
        for index, (left, right) in enumerate(zip(edges[:-1], edges[1:])):
            close = "]" if index == len(edges) - 2 else ")"
            intervals.append(f"[{left}, {right}{close}")
        intervals.append(f"> {edges[-1]}")
        charts.append(comparison_chart(distributions, name, intervals, WEATHER[name], note))
    return charts + [comparison_chart(
        distributions, "precipitacion", RAIN, "Precipitación por clase",
        "El denominador incluye todas las franjas horarias de cada clase. Se separan ausencias, ceros y lluvia. "
        "La categoría de negativos permite detectar mediciones fuera del dominio."
    )]


# ==============================================================================
# PASO 10: Mostrar cobertura y distribución de la etiqueta
# QUÉ: Presentar tasas de meteorología y de positivos con sus denominadores.
# POR QUÉ: Sirven para identificar huecos de datos y preparar la evaluación.
# ==============================================================================
def districts_without_stations(districts):
    config = json.loads((ROOT / "config/districts.json").read_text(encoding="utf-8"))
    assigned = set(map(int, config["estaciones"].values()))
    names = [name for code, name in config["distritos"].items() if int(code) not in assigned]
    data = districts.set_index("distrito").reindex(names).reset_index()
    data = data.sort_values("accidentes")
    fig = px.bar(data, x="accidentes", y="distrito", orientation="h",
                 labels={"accidentes": "Accidentes registrados", "distrito": "Distrito"})
    fig.update_yaxes(automargin=True)
    return chart(fig, f"Distritos sin estación meteorológica asignada ({len(names)})",
                 "El catálogo del proyecto identifica los distritos sin estación asignada. "
                 "Las barras muestran los accidentes registrados en el panel para cada uno.",
                 source="Configuración de estaciones y panel distrito-hora")


def coverage_charts(panel, groups):
    missing = (100 * panel["absent"] / panel["franjas"]).rename_axis("variable").reset_index(name="porcentaje")
    missing.variable = missing.variable.map(WEATHER)
    fig = px.bar(missing.sort_values("porcentaje"), x="porcentaje", y="variable", orientation="h",
                 labels={"porcentaje": "Ausentes (%)", "variable": "Magnitud"})
    fig.update_yaxes(automargin=True)
    charts = [chart(fig, "Valores ausentes por magnitud", "El denominador es el panel completo.")]
    for group, key, axis, title in [
        ("district", "distrito", "Distrito", "Cobertura por distrito"),
        ("annual", "anio", "Año", "Cobertura por año"),
        ("class", "clase", "Clase", "Cobertura con y sin accidentes"),
    ]:
        data = groups[group].copy()
        if group == "class":
            data["clase"] = data.label.map(dict(enumerate(CLASS_NAMES)))
        fig = rate_bar(data, key, axis, "cobertura_pct", "Con alguna medición (%)")
        charts.append(chart(fig, title,
                            "Franjas horarias con al menos una medición finita sobre todas las franjas horarias del grupo."))
    charts.insert(2, districts_without_stations(groups["district"]))
    return charts


def target_charts(groups):
    data = groups["class"].copy()
    data["clase"] = data.label.map(dict(enumerate(CLASS_NAMES)))
    data["proporcion"] = 100 * data.franjas / data.franjas.sum()
    fig = px.bar(data, x="clase", y="franjas", hover_data=["proporcion"], text="proporcion",
                 labels={"clase": "Clase", "franjas": "Franjas horarias", "proporcion": "% del panel"})
    fig.update_traces(texttemplate="%{text:.2f} %", textposition="auto")
    charts = [chart(fig, "Balance de la etiqueta", "La etiqueta vale 0 si no hay accidentes registrados y 1 si hay uno o más.")]
    for group, key, axis, title in [
        ("annual", "anio", "Año", "Franjas horarias positivas por año"),
        ("district", "distrito", "Distrito", "Franjas horarias positivas por distrito"),
    ]:
        data = groups[group]
        fig = rate_bar(data, key, axis, "positivos_pct", "Franjas horarias positivas (%)")
        charts.append(chart(fig, title,
                            "Franjas horarias con uno o más accidentes sobre todas las franjas horarias del grupo."))
    return charts


# ==============================================================================
# PASO 11: Construir el HTML autocontenido
# QUÉ: Insertar Plotly una vez y ordenar el informe en seis secciones.
# POR QUÉ: El navegador puede abrir el archivo local y navegar sin conexión.
# ==============================================================================
STYLE = """
:root{color:#173044;background:#eef3f5;font:16px/1.55 system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0}
header,main{max-width:1420px;margin:auto;padding:26px 28px}
header{background:#153743;color:#fff;padding-top:36px;padding-bottom:34px}
h1,h2,h3{line-height:1.18;margin:0 0 .65rem}
h1{font-size:clamp(1.9rem,4vw,3rem);letter-spacing:-.04em}
h2{font-size:1.6rem}h3{font-size:1.13rem}
p{margin:.45rem 0 1rem}
nav{display:flex;gap:.6rem 1.3rem;flex-wrap:wrap}nav a{color:#c5f2e8;text-underline-offset:4px}
section{margin:0 0 2.5rem;scroll-margin:1rem}
.plots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
article,.table{border:1px solid #d4e1e7;background:#fff;border-radius:12px}
article{min-width:0;padding:15px}article p{font-size:.92rem}
.source{color:#426173;margin:.2rem 0 0}.table{overflow:auto;margin-bottom:1rem}
table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:.65rem .9rem}
th{background:#dcece9}tr+tr{border-top:1px solid #d4e1e7}
@media(max-width:850px){.plots{grid-template-columns:1fr}header,main{padding:20px 14px}}
"""


def render_report(sections):
    nav = "".join(f'<a href="#{key}">{title}</a>' for key, title, _, _ in sections)
    content = []
    for key, title, intro, charts in sections:
        plots = f'<div class="plots">{"".join(charts)}</div>' if charts else ""
        content.append(f'<section id="{key}"><h2>{title}</h2>{intro}{plots}</section>')
    html = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>Accidentes y meteorología · Madrid</title><style>{STYLE}</style>'
            f'<script>{get_plotlyjs()}</script></head><body>'
            '<header><h1>Accidentes y meteorología en Madrid</h1>'
            '<p>Exploración de accidentes registrados y del panel distrito-hora</p>'
            f'<nav aria-label="Secciones">{nav}</nav></header><main>{"".join(content)}</main></body></html>')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(html, encoding="utf-8")


# ==============================================================================
# PASO 12: Ejecutar la exploración
# QUÉ: Leer fuentes, comprobar resultados y guardar las secciones interactivas.
# POR QUÉ: La herramienta ofrece un único recorrido reproducible desde terminal.
# ==============================================================================
def main():
    accidents = accident_summary()
    panel, groups, distributions = panel_summary()
    verify_results(accidents, panel, groups, distributions)
    print(f'Conciliación: {number(accidents["rows"])} expedientes menos {accidents["unassigned"]} '
          f'sin distrito = {number(panel["accidentes"])} accidentes en el panel.', flush=True)
    print(f'Panel: {number(panel["franjas"])} franjas horarias, {number(panel["positivas"])} positivas, '
          f'{percent(panel["medicion"], panel["franjas"])} con alguna medición.', flush=True)
    sections = [
        ("resumen", "Resumen de los datasets", summary_html(accidents, panel), []),
        ("tiempo", "Evolución temporal", "<p>Los recuentos usan exclusivamente el panel.</p>", time_charts(groups)),
        ("distritos", "Patrones por distrito",
         '<p>Consulta también las <a href="#objetivo">proporciones de franjas horarias positivas por distrito</a>.</p>',
         district_charts(groups)),
        ("meteorologia", "Accidentes y meteorología",
         "<p>Comparación descriptiva de meteorología observada durante la propia hora. "
         "Las diferencias no permiten inferir causalidad.</p>", weather_charts(distributions)),
        ("cobertura", "Cobertura y calidad meteorológica",
         "<p>Los faltantes incluyen franjas horarias sin medición finita. La cobertura no garantiza calidad física.</p>",
         coverage_charts(panel, groups)),
        ("objetivo", "Variable objetivo", "<p>La etiqueta describe la ocurrencia registrada por franja horaria.</p>",
         target_charts(groups)),
    ]
    render_report(sections)
    print(f"Informe generado en {OUTPUT}")


if __name__ == "__main__":
    main()
