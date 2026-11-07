"""Reproducible profile of the integrated CSV; original data is not modified."""
import csv
import datetime as dt
import json
from collections import Counter
from pathlib import Path
from statistics import quantiles
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/processed/accidentes_meteorologia_ordenado.csv'
OUT = ROOT / 'reports/eda'
OUT.mkdir(parents=True, exist_ok=True)
numeric = ['velocidad_viento', 'direccion_viento', 'temperatura', 'humedad_relativa', 'presion_barometrica', 'radiacion_solar', 'precipitacion']
with SOURCE.open(encoding='utf-8-sig', newline='') as f:
    reader = csv.DictReader(f, delimiter=';')
    columns = reader.fieldnames
    rows = list(reader)
n = len(rows)
profile = {'fuente': str(SOURCE.relative_to(ROOT)), 'filas': n, 'columnas': columns, 'ausentes': {}, 'numericas': {}, 'fechas_invalidas': 0, 'horas_invalidas': 0}
for col in columns:
    missing = sum(not (r[col] or '').strip() for r in rows)
    profile['ausentes'][col] = {'n': missing, 'porcentaje': round(100 * missing / n, 2)}
for col in numeric:
    values, invalid = [], 0
    for r in rows:
        s = (r[col] or '').strip()
        if s:
            try:
                values.append(float(s))
            except ValueError:
                invalid += 1
    values.sort()
    q1, _, q3 = quantiles(values, n=4, method='inclusive')
    lo, hi = q1 - 1.5*(q3-q1), q3 + 1.5*(q3-q1)
    profile['numericas'][col] = {'validos': len(values), 'invalidos': invalid, 'min': values[0], 'q1': q1, 'q3': q3, 'max': values[-1], 'limite_inferior_iqr': lo, 'limite_superior_iqr': hi, 'fuera_iqr': sum(x < lo or x > hi for x in values)}
for row in rows:
    try: dt.date.fromisoformat(row['fecha_accidente'])
    except ValueError: profile['fechas_invalidas'] += 1
    try: dt.time.fromisoformat(row['hora'].zfill(8))
    except ValueError: profile['horas_invalidas'] += 1
profile['fecha_min'] = min(r['fecha_accidente'] for r in rows if r['fecha_accidente'])
profile['fecha_max'] = max(r['fecha_accidente'] for r in rows if r['fecha_accidente'])
profile['estado_meteorologico'] = dict(Counter(r['estado_meteorológico'] for r in rows))
profile['filas_identicas_adicionales'] = n - len({tuple(r[c] for c in columns) for r in rows})
(OUT / 'perfil_inicial.json').write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
height = 80 + 30 * len(columns)
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="850" height="{height}" viewBox="0 0 850 {height}">', '<rect width="100%" height="100%" fill="white"/>', '<text x="20" y="25" font-family="sans-serif" font-size="18">Valores ausentes por variable (% de filas)</text>']
for i, col in enumerate(columns):
    y = 50 + i*30
    p = profile['ausentes'][col]['porcentaje']
    svg += [f'<text x="20" y="{y+13}" font-family="sans-serif" font-size="12">{escape(col)}</text>', f'<rect x="220" y="{y}" width="{p*5}" height="17" fill="#387a9d"/>', f'<text x="{225+p*5}" y="{y+13}" font-family="sans-serif" font-size="12">{p:.2f}%</text>']
svg.append('</svg>')
(OUT / 'ausentes.svg').write_text('\n'.join(svg), encoding='utf-8')
print(json.dumps(profile, ensure_ascii=False, indent=2))
