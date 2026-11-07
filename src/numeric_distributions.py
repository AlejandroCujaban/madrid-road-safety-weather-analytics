"""Distributions of the integrated dataset without altering original observations."""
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
columns = ['velocidad_viento', 'direccion_viento', 'temperatura', 'humedad_relativa', 'presion_barometrica', 'radiacion_solar', 'precipitacion']
df = pd.read_csv(SOURCE, sep=';', usecols=columns, dtype=str, keep_default_na=False)
parts = ['<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Distribuciones numéricas</title></head><body><h1>Distribuciones numéricas: accidentes y meteorología</h1><p>Frecuencias de filas con valor numérico finito; sin eliminar valores extremos. La vista central muestra P1–P99, salvo precipitación, que muestra valores positivos. Unidades pendientes de verificación. Cada gráfico usa 40 intervalos de igual anchura; dirección del viento usa 36 intervalos fijos de 10 grados.</p>']
summary = {'fuente': str(SOURCE.relative_to(ROOT)), 'sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(), 'filas': len(df), 'variables': {}}
first = True
for col in columns:
    raw = df[col].str.strip()
    parsed = pd.to_numeric(raw.replace('', np.nan), errors='coerce')
    x = parsed[np.isfinite(parsed)].to_numpy()
    p1, q1, median, q3, p99 = np.quantile(x, [.01, .25, .5, .75, .99])
    central = x[(x >= p1) & (x <= p99)] if col != 'precipitacion' else x[x > 0]
    summary['variables'][col] = {'n': len(x), 'vacios': int((raw == '').sum()), 'no_numericos_o_no_finitos': int(((raw != '') & ~np.isfinite(parsed)).sum()), 'min': float(x.min()), 'p1': float(p1), 'q1': float(q1), 'mediana': float(median), 'q3': float(q3), 'p99': float(p99), 'max': float(x.max()), 'ceros': int((x == 0).sum()), 'n_vista_detalle': len(central)}
    if col == 'humedad_relativa':
        summary['variables'][col]['fuera_0_100'] = int(((x < 0) | (x > 100)).sum())
    for title, vals, detail in [('rango completo', x, False), ('detalle: valores positivos' if col == 'precipitacion' else 'detalle: P1–P99', central, True)]:
        bins = np.arange(0, 361, 10) if col == 'direccion_viento' else 40
        counts, edges = np.histogram(vals, bins=bins)
        centers = (edges[:-1] + edges[1:]) / 2
        labels = [f'[{a:.3g}, {b:.3g}{"]" if i == len(counts)-1 else ")"}' for i, (a, b) in enumerate(zip(edges[:-1], edges[1:]))]
        fig = go.Figure(go.Bar(x=centers, y=counts, width=np.diff(edges)*.98, customdata=labels, marker_color='#327c9d', hovertemplate='Intervalo %{customdata}<br>Filas: %{y}<extra></extra>'))
        fig.update_layout(title=f'{col} — {title} (n={len(vals):,}; ausentes={int((raw == "").sum()):,})', xaxis_title=f'{col} (unidades por verificar)', yaxis_title='Número de filas', template='plotly_white', bargap=0.02)
        parts.append(pio.to_html(fig, full_html=False, include_plotlyjs=True if first else False))
        first = False
parts.append('</body></html>')
(OUT / 'distribuciones_numericas.html').write_text('\n'.join(parts), encoding='utf-8')
(OUT / 'distribuciones_numericas.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False, indent=2))
