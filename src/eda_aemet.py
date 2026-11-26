"""Genera el EDA independiente de las fuentes y productos AEMET."""
import pandas as pd
import plotly.express as px

from eda_datasets import inventory, inventory_html, inventory_chart, numbers, chart, render_report
from project_paths import ROOT, AEMET, aemet_daily_input

OUTPUT = ROOT / 'reports/eda/aemet/eda.html'
HOURLY = AEMET / '02.3-aemet_horario/panel_distrito_hora.csv'
DAILY = ROOT / 'data/aemet/02-diarios/diarios_estacion.csv'
WEATHER = ['tmed', 'tmin', 'tmax', 'prec', 'velmedia', 'racha', 'sol',
           'hrMedia', 'hrMin', 'hrMax', 'presMax', 'presMin', 'pintMax']


# ==============================================================================
# PASO 1: Contar horas, episodios y ausencias por año y distrito
# QUÉ: Leer el panel AEMET por bloques conservando únicamente sus agregados.
# POR QUÉ: Su calendario completo incluye horas con valores meteorológicos supuestos.
# ==============================================================================
def hourly_summary():
    fields = ['fecha_hora', 'distrito', *WEATHER]
    groups = {'anio': [], 'distrito': [], 'hora': []}
    missing = pd.Series(0, index=WEATHER)
    for block in pd.read_csv(HOURLY, sep=';', usecols=fields, dtype='string', chunksize=100_000):
        time = pd.to_datetime(block.fecha_hora, utc=True).dt.tz_convert('Europe/Madrid')
        weather = block[WEATHER].apply(numbers)
        missing += weather.isna().sum()
        facts = pd.DataFrame(dict(anio=time.dt.year, hora=time.dt.hour, distrito=block.distrito,
                                  horas=1, lluvia=weather.pintMax.gt(0).astype(int)))
        for key in groups:
            groups[key].append(facts.groupby(key)[['horas', 'lluvia']].sum())
    for key in groups:
        groups[key] = pd.concat(groups[key]).groupby(level=0).sum().reset_index()
        groups[key]['lluvia_pct'] = 100 * groups[key].lluvia / groups[key].horas
    total = int(groups['anio'].horas.sum())
    if any(int(group.horas.sum()) != total for group in groups.values()):
        raise ValueError('Las agrupaciones horarias AEMET no concilian.')
    return groups, missing, total


# ==============================================================================
# PASO 2: Resumir las mediciones diarias originales
# QUÉ: Calcular temperatura mensual y estados diarios de lluvia en las estaciones.
# POR QUÉ: Esta vista conserva la unidad estación-día de la fuente observada.
# ==============================================================================
def daily_charts():
    data = pd.read_csv(DAILY, sep=';', usecols=['fecha', 'tmed', 'prec'], dtype='string')
    date = pd.to_datetime(data.fecha, format='%Y-%m-%d')
    data['mes'] = date.dt.strftime('%Y-%m')
    data['anio'] = date.dt.year
    data['temperatura'] = numbers(data.tmed)
    rain = numbers(data.prec)
    data['estado'] = 'Sin identificar'
    data.loc[rain.eq(0).fillna(False), 'estado'] = 'Sin lluvia'
    wet = rain.gt(0).fillna(False) | data.prec.str.strip().str.lower().eq('ip').fillna(False)
    data.loc[wet, 'estado'] = 'Lluvia'
    monthly = data.groupby('mes').temperatura.mean().reset_index()
    fig = px.line(monthly, x='mes', y='temperatura', markers=True,
                  labels={'mes': 'Mes', 'temperatura': 'Temperatura media observada (°C)'})
    charts = [chart(fig, 'Temperatura media por mes',
                    'Media de los registros estación-día con temperatura disponible.', 'Diarios originales AEMET')]
    counts = data.groupby(['anio', 'estado']).size().reset_index(name='registros')
    fig = px.bar(counts, x='anio', y='registros', color='estado',
                 labels={'anio': 'Año', 'registros': 'Registros estación-día', 'estado': 'Precipitación'})
    charts.append(chart(fig, 'Lluvia en los diarios originales',
                        'Los registros Ip se incluyen como lluvia. Cada año usa los días efectivamente publicados.',
                        'Diarios originales AEMET'))
    return charts


# ==============================================================================
# PASO 3: Comparar la reconstrucción horaria por calendario y distrito
# QUÉ: Mostrar horas disponibles y porcentaje con intensidad reconstruida positiva.
# POR QUÉ: El denominador incluye los ceros asumidos y las fechas sin observación.
# ==============================================================================
def hourly_charts(groups):
    charts = []
    configurations = [('anio', 'Año', 'Horas por año', 'horas', 'Horas-distrito'),
                      ('distrito', 'Distrito', 'Lluvia reconstruida por distrito', 'lluvia_pct', 'Horas con lluvia (%)'),
                      ('hora', 'Hora local', 'Lluvia reconstruida por hora local', 'lluvia_pct', 'Horas con lluvia (%)')]
    for key, axis, title, value, label in configurations:
        fig = px.bar(groups[key], x=key, y=value,
                     hover_data=['horas', 'lluvia'], labels={key: axis, value: label})
        charts.append(chart(fig, title, 'Intensidad reconstruida con el perfil 50 % / 100 % / 50 %. '
                            'El calendario abarca 2019–2026 completos.', 'Panel horario AEMET'))
    return charts


# ==============================================================================
# PASO 4: Mostrar la cobertura de los campos diarios en el panel horario
# QUÉ: Calcular ausencias numéricas de cada campo sobre todas las horas del panel.
# POR QUÉ: La lluvia cero supuesta y la ausencia de otras magnitudes tienen distinto origen.
# ==============================================================================
def coverage_chart(missing, total):
    data = (100 * missing / total).rename_axis('campo').reset_index(name='porcentaje')
    fig = px.bar(data.sort_values('porcentaje'), x='porcentaje', y='campo', orientation='h',
                 labels={'porcentaje': 'Sin valor numérico (%)', 'campo': 'Campo de fuente'})
    fig.update_yaxes(automargin=True)
    return chart(fig, 'Disponibilidad numérica por campo',
                 'Ip, Acum y otros códigos especiales se conservan en el CSV. Aquí se cuentan como valores '
                 'sin magnitud numérica. pintMax incorpora los ceros supuestos.', 'Panel horario AEMET')


# ==============================================================================
# PASO 5: Mostrar los accidentes del producto diario AEMET
# QUÉ: Agregar por año los recuentos ya preparados en el panel distrito-día.
# POR QUÉ: La cobertura de accidentes llega hasta agosto de 2026, mientras el calendario horario es completo.
# ==============================================================================
def accident_chart():
    path = aemet_daily_input() / 'panel_distrito_dia.csv'
    data = pd.read_csv(path, sep=';', usecols=['anio', 'num_accidentes'])
    annual = data.groupby('anio').num_accidentes.sum().reset_index()
    fig = px.bar(annual, x='anio', y='num_accidentes',
                 labels={'anio': 'Año', 'num_accidentes': 'Accidentes registrados'})
    return chart(fig, 'Accidentes del panel diario por año',
                 'Este producto diario contiene los 21 distritos y contexto AEMET disponible en cinco. '
                 '2026 cubre enero–agosto.', 'Panel distrito-día de la rama AEMET')


# ==============================================================================
# PASO 6: Ejecutar y publicar el informe AEMET
# QUÉ: Integrar inventario, meteorología original, reconstrucción y cobertura.
# POR QUÉ: Un único comando genera HTML, CSV y JSON propios de esta rama.
# ==============================================================================
def main():
    counts = inventory('aemet')
    groups, missing, total = hourly_summary()
    sections = [
        ('inventario', 'Registros, lluvia y sol', inventory_html(counts, 'aemet'),
         [chart(inventory_chart(counts), 'Registros según precipitación',
                'Cada barra usa la unidad indicada en la tabla.', 'Datasets AEMET')]),
        ('diarios', 'Meteorología diaria original',
         '<p>Las medias y máximos diarios conservan su granularidad de origen.</p>', daily_charts()),
        ('horario', 'Calendario y lluvia reconstruida',
         '<p>El pico usa horaPIntMax en UTC. Las tres franjas pueden cruzar medianoche. '
         'Las horas sin episodio o sin hora concreta reciben cero según el supuesto acordado.</p>', hourly_charts(groups)),
        ('cobertura', 'Cobertura meteorológica',
         '<p>La insolación sol es diaria y se repite como contexto en las filas horarias.</p>',
         [coverage_chart(missing, total)]),
        ('accidentes', 'Accidentes asociados al contexto diario',
         '<p>Los recuentos se obtienen del producto de accidentes preparado en esta rama.</p>', [accident_chart()]),
    ]
    render_report(sections, OUTPUT, 'Accidentes y meteorología · AEMET',
                  'Diarios originales y reconstrucción horaria de los cinco distritos AEMET')
    print(f'Informe generado en {OUTPUT}', flush=True)


if __name__ == '__main__':
    main()
