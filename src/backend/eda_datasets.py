"""Inventario agregado de datasets y disponibilidad de lluvia e insolación."""
from html import escape
import json

import numpy as np
import pandas as pd
import plotly.express as px
from plotly.offline import get_plotlyjs

from project_paths import ROOT, AYUNTAMIENTO, AEMET, aemet_daily_input


# ==============================================================================
# PASO 1: Declarar las tablas de datos y la unidad real de cada fila
# QUÉ: Relacionar las fuentes originales con sus productos diarios y horarios.
# POR QUÉ: Los recuentos de personas, accidentes y horas tienen denominadores distintos.
# ==============================================================================
def datasets(source):
    daily = aemet_daily_input()
    sources = [
        ('Accidentes originales', list((ROOT / 'data/accidentes').glob('accidentes-*.csv')),
         'Persona implicada en un accidente', None, None, None, None),
        ('Meteorología municipal original', list((ROOT / 'data/meteorologia').glob('*.csv')),
         'Estación × magnitud × día, con hasta 24 mediciones', None, None, None, None),
        ('Ayuntamiento · accidentes', [AYUNTAMIENTO / '01-accidentes_meteorologia_ayuntamiento.csv'],
         'Accidente consolidado', 'precipitacion', 'radiacion_solar', None, None),
        ('Ayuntamiento · panel horario', [AYUNTAMIENTO / '02-panel_distrito_hora.csv'],
         'Distrito × hora', 'precipitacion', 'radiacion_solar', None, None),
        ('AEMET · diarios originales', [ROOT / 'data/aemet/02-diarios/diarios_estacion.csv'],
         'Estación × día', 'prec', 'sol', None, None),
        ('AEMET · meteorología diaria', [daily / 'meteorologia_distrito_dia.csv'],
         'Distrito × día con registro AEMET', 'aemet_prec_diaria', 'aemet_sol_diaria',
         'aemet_n_prec_ip', 'aemet_n_prec_acum'),
        ('AEMET · accidentes', [daily / 'accidentes_aemet_diario.csv'],
         'Accidente consolidado con contexto diario', 'aemet_prec_diaria', 'aemet_sol_diaria',
         'aemet_n_prec_ip', 'aemet_n_prec_acum'),
        ('AEMET · panel diario', [daily / 'panel_distrito_dia.csv'],
         'Distrito × día de los 21 distritos', 'aemet_prec_diaria', 'aemet_sol_diaria',
         'aemet_n_prec_ip', 'aemet_n_prec_acum'),
        ('AEMET · panel horario', [AEMET / '02.3-aemet_horario/panel_distrito_hora.csv'],
         'Distrito × hora de los cinco distritos AEMET', 'pintMax', 'sol', None, None),
    ]

    if source == 'ayuntamiento':
        return sources[:4]
    if source == 'aemet':
        return sources[4:]
    raise ValueError(f'Fuente desconocida: {source}')


# ==============================================================================
# PASO 2: Reconocer números y códigos de precipitación de las fuentes
# QUÉ: Normalizar coma decimal y separar lluvia, cero e información insuficiente.
# POR QUÉ: Ip indica lluvia inapreciable y Acum no identifica la lluvia de ese día.
# ==============================================================================
def numbers(values):
    text = values.astype('string').str.strip().str.replace(',', '.', regex=False)
    numeric = pd.to_numeric(text, errors='coerce')
    return numeric.where(np.isfinite(numeric))


def rain_counts(block, rain, trace=None, accumulated=None):
    value = numbers(block[rain])
    text = block[rain].astype('string').str.strip().str.lower()
    ip = text.eq('ip').fillna(False)
    acum = text.eq('acum').fillna(False)
    if trace:
        ip = ip | numbers(block[trace]).gt(0).fillna(False)
    if accumulated:
        acum = acum | numbers(block[accumulated]).gt(0).fillna(False)
    wet = value.gt(0).fillna(False) | ip
    dry = value.eq(0).fillna(False) & ~ip & ~acum
    return dict(lluvia=int(wet.sum()), sin_lluvia=int(dry.sum()),
                lluvia_sin_identificar=int((~(wet | dry)).sum()), trazas=int(ip.sum()))


def sun_counts(block, solar):
    value = numbers(block[solar])
    positive = value.gt(0).fillna(False)
    zero = value.eq(0).fillna(False)
    return dict(sol_positivo=int(positive.sum()), sol_cero=int(zero.sum()),
                sol_sin_identificar=int((~(positive | zero)).sum()))


# ==============================================================================
# PASO 3: Contar registros de cada CSV por bloques
# QUÉ: Leer solo las columnas meteorológicas necesarias y conciliar categorías.
# POR QUÉ: El inventario completo se calcula sin cargar datos personales en memoria.
# ==============================================================================
def profile(spec):
    name, paths, unit, rain, solar, trace, accumulated = spec
    if not paths or any(not p.is_file() for p in paths):
        raise FileNotFoundError(f'Faltan las fuentes del inventario: {name}')
    result = dict(dataset=name, registros=0, unidad=unit,
                  archivos=' | '.join(str(p.relative_to(ROOT)) for p in sorted(paths)))
    fields = [c for c in [rain, solar, trace, accumulated] if c]
    for path in sorted(paths):
        selected = fields or [pd.read_csv(path, sep=';', nrows=0).columns[0]]
        blocks = pd.read_csv(path, sep=';', usecols=selected, dtype='string', chunksize=100_000)
        for block in blocks:
            result['registros'] += len(block)
            counts = dict(**rain_counts(block, rain, trace, accumulated),
                          **sun_counts(block, solar)) if rain else {}
            for key, value in counts.items():
                result[key] = result.get(key, 0) + value
    if rain:
        assert sum(result[k] for k in ['lluvia', 'sin_lluvia', 'lluvia_sin_identificar']) == result['registros']
        assert sum(result[k] for k in ['sol_positivo', 'sol_cero', 'sol_sin_identificar']) == result['registros']
    print(f"{name}: {result['registros']:,} registros; {unit}.", flush=True)
    return result


# ==============================================================================
# PASO 4: Guardar un resumen reproducible y las reglas de lectura
# QUÉ: Exportar los recuentos y sus unidades en CSV y JSON.
# POR QUÉ: Los datos usados en el EDA quedan consultables sin abrir el HTML.
# ==============================================================================
NOTES = (
    'Cada recuento utiliza la unidad de fila indicada. Las tablas derivadas comparten registros de origen. '
    'Lluvia y sol se cuentan independientemente y pueden coincidir. '
    'El valor cero solar puede corresponder a noche o a ausencia de insolación registrada. '
)
SOURCE_NOTES = {
    'ayuntamiento': 'La precipitación positiva indica lluvia y el cero indica ausencia de lluvia. '
                    'Las ausencias o valores negativos quedan sin identificar. Sol positivo significa '
                    'radiación solar mayor que cero. Las fuentes originales tienen otra granularidad '
                    'y su clasificación meteorológica por fila aparece como No aplica.',
    'aemet': 'Lluvia significa precipitación positiva o traza Ip; Acum y valores ausentes o negativos '
             'quedan sin identificar cuando falta evidencia positiva. El panel horario usa pintMax '
             'reconstruido y sus ceros incluyen los supuestos acordados. Sol positivo indica insolación '
             'diaria mayor que cero. Ese valor se repite como contexto del día en filas horarias o de accidentes.',
}


def inventory(source):
    rows = [profile(spec) for spec in datasets(source)]
    folder = ROOT / 'reports/eda' / source
    folder.mkdir(parents=True, exist_ok=True)
    data = pd.DataFrame(rows)
    for name in ['registros', 'lluvia', 'sin_lluvia', 'lluvia_sin_identificar', 'trazas',
                 'sol_positivo', 'sol_cero', 'sol_sin_identificar']:
        data[name] = data[name].astype('Int64')
    data.to_csv(folder / 'resumen_datasets.csv', sep=';', index=False)
    (folder / 'resumen_datasets.json').write_text(
        json.dumps(dict(fuente=source, reglas=NOTES + SOURCE_NOTES[source], datasets=rows), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return data


# ==============================================================================
# PASO 5: Mostrar la granularidad y los recuentos meteorológicos
# QUÉ: Preparar tablas y barras con denominadores explícitos para cada dataset.
# POR QUÉ: Las filas de un contexto diario no equivalen a horas de sol observadas.
# ==============================================================================
def inventory_html(data, source):
    columns = ['dataset', 'registros', 'unidad', 'lluvia', 'sin_lluvia', 'lluvia_sin_identificar']
    labels = ['Dataset', 'Registros', 'Cada fila representa', 'Lluvia', 'Sin lluvia', 'Lluvia sin identificar']
    table = data[columns].copy()
    for name in ['registros', 'lluvia', 'sin_lluvia', 'lluvia_sin_identificar']:
        table[name] = table[name].map(lambda x: 'No aplica' if pd.isna(x) else f'{int(x):,}'.replace(',', '.'))
    table.columns = labels
    sun = data.loc[data.sol_positivo.notna(), ['dataset', 'sol_positivo', 'sol_cero', 'sol_sin_identificar']].copy()
    for name in ['sol_positivo', 'sol_cero', 'sol_sin_identificar']:
        sun[name] = sun[name].map(lambda x: f'{int(x):,}'.replace(',', '.'))
    sun.columns = ['Dataset', 'Campo solar positivo', 'Campo solar cero', 'Sol sin identificar']
    return (f'<div class="table">{table.to_html(index=False, escape=True, border=0)}</div>'
            f'<div class="table">{sun.to_html(index=False, escape=True, border=0)}</div>'
            f'<p>{escape(NOTES + SOURCE_NOTES[source])}</p>')


def inventory_chart(data):
    counted = data.loc[data.lluvia.notna()]
    values = counted.melt(id_vars=['dataset'], value_vars=['lluvia', 'sin_lluvia', 'lluvia_sin_identificar'],
                          var_name='estado', value_name='cantidad')
    values['estado'] = values.estado.map({'lluvia': 'Lluvia', 'sin_lluvia': 'Sin lluvia',
                                          'lluvia_sin_identificar': 'Sin identificar'})
    fig = px.bar(values, x='cantidad', y='dataset', color='estado', orientation='h',
                 labels={'cantidad': 'Registros de la unidad indicada en la tabla', 'dataset': 'Dataset',
                         'estado': 'Precipitación'},
                 color_discrete_map={'Lluvia': '#277da8', 'Sin lluvia': '#e0aa3e', 'Sin identificar': '#a8afb4'})
    fig.update_layout(height=460, barmode='stack')
    return fig


# ==============================================================================
# PASO 6: Presentar los gráficos y el informe autónomo de cada fuente
# QUÉ: Compartir el formato HTML con título y destino explícitos.
# POR QUÉ: Ambos comandos generan informes independientes con la misma presentación.
# ==============================================================================
def chart(fig, title, description, source="Panel distrito-hora"):
    fig.update_layout(template="plotly_white", margin=dict(l=52, r=26, t=24, b=58),
                      font=dict(family="system-ui, sans-serif", color="#173044"), height=fig.layout.height or 345)
    plot = fig.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})
    return (f'<article><h3>{title}</h3><p>{description}</p>{plot}'
            f'<p class="source">Fuente · {source}</p></article>')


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


def render_report(sections, output, title, subtitle):
    nav = "".join(f'<a href="#{key}">{title}</a>' for key, title, _, _ in sections)
    content = []
    for key, title, intro, charts in sections:
        plots = f'<div class="plots">{"".join(charts)}</div>' if charts else ""
        content.append(f'<section id="{key}"><h2>{title}</h2>{intro}{plots}</section>')
    html = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style>'
            f'<script>{get_plotlyjs()}</script></head><body>'
            f'<header><h1>{escape(title)}</h1>'
            f'<p>{escape(subtitle)}</p>'
            f'<nav aria-label="Secciones">{nav}</nav></header><main>{"".join(content)}</main></body></html>')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
