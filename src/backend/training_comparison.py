"""Actualiza la tabla de entrenamientos a partir de sus métricas publicadas."""
import argparse
import csv
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / 'data/processed'
REPORT = ROOT / 'reports/comparacion_entrenamientos.csv'
from project_paths import AYUNTAMIENTO, AEMET as AEMET_ROOT
MUNICIPAL = AYUNTAMIENTO / '02-panel_distrito_hora'
AEMET = AEMET_ROOT / '02.3-aemet_horario/panel_distrito_hora'
# La identidad del entrenamiento viene del JSON, incluso para las carpetas anteriores.
MODELS = {
    'historica': ('03.1', 'Frecuencia histórica', 'Distrito y calendario'),
    'logistica': ('03.1', 'Regresión logística', 'Distrito y calendario'),
    'lr_estacion': ('03.2', 'Regresión logística', 'Estación'),
    'RF_A': ('03.3', 'Random Forest', 'Distrito y calendario'),
    'GBT_A': ('03.4', 'Gradient Boosted Trees', 'Distrito y calendario'),
    'LR_METEO': ('04.1', 'Regresión logística', 'Distrito, calendario y clima horario'),
    'lr_meteo': ('04.2', 'Regresión logística', 'Clima diario'),
    'RF_B': ('04.3', 'Random Forest', 'Distrito, calendario y clima horario'),
    'lr_estacion_meteo': ('04.4', 'Regresión logística', 'Estación y clima diario'),
    'GBT_B': ('04.5', 'Gradient Boosted Trees', 'Distrito, calendario y clima horario'),
    'rf_estacion_meteo': ('04.6', 'Random Forest', 'Estación y clima diario'),
}
# Modelos de recuento (pasos 03.6, 04.9 y 04.10): la tasa λ se evalúa como P(≥1) = 1 − e^(−λ).
COUNT_ALGORITHMS = {'LR': 'Regresión lineal (recuento)', 'GLM': 'GLM Poisson (recuento)',
                    'DT': 'Árbol de decisión (recuento)', 'RF': 'Random Forest (recuento)',
                    'GBT': 'Gradient Boosted Trees (recuento)'}
COUNT_VARIANTS = {'A': ('03.6', 'Distrito, calendario e historial'),
                  'B': ('04.9', 'Historial y clima horario municipal (misma hora)'),
                  'C': ('04.9', 'Historial y clima horario municipal (hora anterior)'),
                  'D': ('04.10', 'Historial y clima diario AEMET (mismo día)'),
                  'E': ('04.10', 'Historial y clima diario AEMET (día anterior)')}
for _code, _algorithm in COUNT_ALGORITHMS.items():
    for _variant, (_step, _inputs) in COUNT_VARIANTS.items():
        MODELS[f'{_code}_CONTEO_{_variant}'] = (_step, _algorithm, _inputs)
MEASURES = ['pr_auc', 'brier', 'precision', 'recall', 'f1']
FIELDS = ['posicion', 'paso', 'dataset', 'modelo', 'algoritmo', 'entradas', 'entrenamiento', 'validacion',
          'horas_validacion', 'horas_positivas', 'umbral', *MEASURES, 'panel', 'metricas', 'fecha_metricas_utc']


# ==============================================================================
# PASO 1: Identificar únicamente los modelos entrenados en esa ejecución
# QUÉ: Leer también los formatos municipales y el antiguo informe AEMET conjunto.
# POR QUÉ: Las referencias copiadas en otros informes ya tienen su propia fila.
# ==============================================================================
def trained_scores(report):
    if 'modelos' in report and 'muestras' in report:
        return report['modelos'], AEMET
    if 'modelos_conteo' in report:
        return report['modelos_conteo'], MUNICIPAL
    if report.get('nivel') in ('diario', 'horario'):
        # Recuentos diarios o de un solo distrito: otra población, sin fila en la tabla.
        return {}, MUNICIPAL
    name = report.get('modelo')
    if name == 'LR_METEO':
        return {name: report['meteorologica']}, MUNICIPAL
    if name in MODELS and 'evaluacion_2025' in report:
        return {name: report['evaluacion_2025'][name]}, MUNICIPAL
    if 'logistica' in report and 'historica' in report:
        return {n: report[n] for n in ('historica', 'logistica')}, MUNICIPAL
    raise ValueError('Formato de métricas de entrenamiento desconocido.')


# ==============================================================================
# PASO 2: Conservar la procedencia y la población de cada métrica
# QUÉ: Mostrar la ruta portable en el repositorio y las horas realmente evaluadas.
# POR QUÉ: Dos paneles pueden usar 2025 y cubrir distritos o muestras distintos.
# ==============================================================================
def path_label(path):
    path = path.resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def report_rows(path, panel=None):
    report = json.loads(path.read_text(encoding='utf-8'))
    scores, default = trained_scores(report)
    panel = panel or (ROOT / report['panel'] if 'panel' in report else default)
    year = report.get('anio_validacion', report.get('validacion'))
    years = report.get('anios_entrenamiento') or report['entrenamiento']
    date = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec='microseconds')
    dataset = 'AEMET diario' if default == AEMET else 'Ayuntamiento'
    rows = []
    for name, metrics in scores.items():
        step, algorithm, features = MODELS[name]
        matrix = metrics['matriz_confusion']
        rows.append(dict(paso=step, dataset=dataset, modelo=name, algoritmo=algorithm, entradas=features,
                         entrenamiento=f'{min(years)}–{max(years)}', validacion=year,
                         horas_validacion=sum(matrix.values()), horas_positivas=matrix['tp'] + matrix['fn'],
                         umbral=report['umbral'], **{k: metrics[k] for k in MEASURES},
                         panel=path_label(panel), metricas=path_label(path), fecha_metricas_utc=date))
    return rows


# ==============================================================================
# PASO 3: Ordenar las evaluaciones y asignar el podio
# QUÉ: Priorizar PR-AUC mayor y usar Brier menor para resolver empates.
# POR QUÉ: La posición debe recalcularse con los resultados vigentes de la tabla.
# ==============================================================================
def ranked_rows(rows):
    ordered = sorted(rows, key=lambda r: (-float(r['pr_auc']), float(r['brier']),
                                          r['dataset'], r['panel'], r['modelo'], str(r['validacion'])))
    previous = None
    position = 0
    ranked = []
    for index, row in enumerate(ordered, 1):
        scores = (float(row['pr_auc']), float(row['brier']))
        if scores != previous:
            position = index
        ranked.append(dict(row, posicion=position))
        previous = scores
    return ranked


# ==============================================================================
# PASO 4: Actualizar la última evaluación por modelo, panel y año sin perder filas
# QUÉ: Bloquear la actualización y sustituir el CSV completo en una sola operación.
# POR QUÉ: Dos entrenamientos pueden finalizar a la vez o reimportar métricas antiguas.
# ==============================================================================
def update_table(rows, destination=None):
    destination = destination or REPORT
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = os.open(destination.parent, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = []
        if destination.is_file():
            with destination.open(encoding='utf-8', newline='') as source:
                previous = list(csv.DictReader(source, delimiter=';'))
        latest = {}
        for row in [*previous, *rows]:
            key = (row['panel'], str(row['validacion']), row['modelo'])
            if key not in latest or row['fecha_metricas_utc'] >= latest[key]['fecha_metricas_utc']:
                latest[key] = row
        with NamedTemporaryFile(mode='w', dir=destination.parent, encoding='utf-8', newline='', delete=False) as tmp:
            temp_path = Path(tmp.name)
            writer = csv.DictWriter(tmp, fieldnames=FIELDS, delimiter=';', lineterminator='\n')
            writer.writeheader()
            writer.writerows(ranked_rows(latest.values()))
        temp_path.replace(destination)
    finally:
        os.close(lock)
    print(f'Tabla comparativa actualizada en {destination}', flush=True)


# ==============================================================================
# PASO 5: Importar resultados publicados sin iniciar Spark
# QUÉ: Permitir la actualización automática y la recuperación desde metricas.json.
# POR QUÉ: Las ejecuciones anteriores también deben figurar sin volver a entrenar.
# ==============================================================================
def register(output, panel):
    update_table(report_rows(output / 'metricas.json', panel))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metricas', nargs='*', type=Path, help='Archivos metricas.json de entrenamientos.')
    parser.add_argument('--panel', type=Path, help='Ruta del panel usado en la ejecución importada.')
    parser.add_argument('--tabla', type=Path, default=REPORT)
    args = parser.parse_args()
    if args.panel and len(args.metricas) != 1:
        parser.error('--panel requiere un solo archivo de métricas.')
    paths = args.metricas or sorted(PROCESSED.rglob('metricas.json'))
    if not paths:
        parser.error('No se encontraron métricas publicadas.')
    rows = [row for path in paths for row in report_rows(path, args.panel)]
    update_table(rows, args.tabla)


if __name__ == '__main__':
    main()
