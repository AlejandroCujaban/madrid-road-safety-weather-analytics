"""Descriptive row-level relationships in the integrated dataset; data is unchanged."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/processed/accidentes_meteorologia_ordenado.csv'
OUT = ROOT / 'reports/eda'
OUT.mkdir(parents=True, exist_ok=True)
cols = ['velocidad_viento', 'temperatura', 'humedad_relativa', 'presion_barometrica', 'radiacion_solar', 'precipitacion']
df = pd.read_csv(SOURCE, sep=';', usecols=cols + ['estado_meteorológico'], dtype=str, keep_default_na=False)
for c in cols:
    df[c] = pd.to_numeric(df[c].replace('', np.nan), errors='coerce').replace([np.inf, -np.inf], np.nan)
summary = {'fuente': str(SOURCE.relative_to(ROOT)), 'sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(), 'filas': len(df), 'pares': {}, 'estado_precipitacion': {}}
parts = ['<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Relaciones meteorológicas</title></head><body><h1>Relaciones meteorológicas entre filas con accidentes</h1><p>Datos integrados; las mediciones son promedios de estaciones por distrito y hora. Unidades pendientes de verificación. No se infiere causalidad. Correlaciones calculadas por pares completos, con todos los valores numéricos finitos.</p>']
first = True
def add(fig):
    global first
    fig.update_layout(template='plotly_white')
    parts.append(pio.to_html(fig, full_html=False, include_plotlyjs=True if first else False))
    first = False

corr = df[cols].corr(method='pearson', min_periods=2)
counts = df[cols].notna().astype(int).T.dot(df[cols].notna().astype(int))
for i, a in enumerate(cols):
    for b in cols[i+1:]:
        summary['pares'][f'{a} / {b}'] = {'n': int(counts.loc[a,b]), 'pearson': float(corr.loc[a,b])}
fig = go.Figure(go.Heatmap(z=corr.values, x=cols, y=cols, zmin=-1, zmax=1, colorscale='RdBu', reversescale=True, customdata=counts.values, hovertemplate='%{y} / %{x}<br>r=%{z:.3f}<br>n=%{customdata}<extra></extra>', colorbar_title='Pearson r'))
fig.update_layout(title='Correlaciones de Pearson por pares completos', xaxis_title='Variable', yaxis_title='Variable', height=650)
add(fig)
for a, b in [('temperatura','humedad_relativa'), ('temperatura','radiacion_solar'), ('humedad_relativa','precipitacion'), ('velocidad_viento','presion_barometrica')]:
    pair = df[[a,b]].dropna()
    # Fixed percentile bounds only improve readability; full-data correlation remains separate.
    lo, hi = pair.quantile(.01), pair.quantile(.99)
    view = pair[(pair[a] >= lo[a]) & (pair[a] <= hi[a]) & (pair[b] >= lo[b]) & (pair[b] <= hi[b])]
    summary['pares'][f'{a} / {b}']['n_detalle'] = len(view)
    summary['pares'][f'{a} / {b}']['pearson_detalle'] = float(view[a].corr(view[b]))
    h, xe, ye = np.histogram2d(view[a], view[b], bins=40)
    fig = go.Figure(go.Heatmap(x=(xe[:-1]+xe[1:])/2, y=(ye[:-1]+ye[1:])/2, z=h.T, colorscale='Viridis', colorbar_title='Filas', hovertemplate=f'{a}: %{{x:.2f}}<br>{b}: %{{y:.2f}}<br>Filas: %{{z}}<extra></extra>'))
    fig.update_layout(title=f'{a} y {b}: concentración P1–P99 de cada variable<br><sup>{len(view):,} de {len(pair):,} pares; valores fuera de la vista: {len(pair)-len(view):,}</sup>', xaxis_title=f'{a} (unidad por verificar)', yaxis_title=f'{b} (unidad por verificar)')
    add(fig)

data = df[df['estado_meteorológico'].str.strip().ne('') & df['precipitacion'].notna()].copy()
data['positiva'] = data['precipitacion'] > 0
group = data.groupby('estado_meteorológico', sort=False)['positiva'].agg(['size','sum'])
group['proporcion'] = group['sum'] / group['size']
group = group.sort_values('size', ascending=False)
for name, row in group.iterrows():
    summary['estado_precipitacion'][name] = {'n': int(row['size']), 'positiva': int(row['sum']), 'porcentaje_positiva': float(row['proporcion']*100)}
fig = go.Figure(go.Bar(x=group.index, y=group['proporcion']*100, customdata=np.stack([group['size'], group['sum']], axis=-1), marker_color='#327c9d', hovertemplate='%{x}<br>Positiva: %{customdata[1]} / %{customdata[0]}<br>%{y:.1f}%<extra></extra>'))
fig.update_layout(title='Precipitación positiva según estado meteorológico registrado<br><sup>Solo filas con ambas variables disponibles; tamaños en cada barra al pasar el cursor</sup>', xaxis_title='Estado registrado', yaxis_title='Filas con precipitación positiva (%)', yaxis_range=[0,100])
add(fig)
parts.append('</body></html>')
(OUT / 'relaciones_iniciales.html').write_text('\n'.join(parts), encoding='utf-8')
(OUT / 'relaciones_iniciales.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False, indent=2))
