"""CSV de consulta para tablas Spark e informes de calidad y métricas."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory


# ==============================================================================
# PASO 1: Exportar una tabla completa como archivo CSV
# QUÉ: Escribir UTF-8, cabecera, separador ; y offset en las horas.
# POR QUÉ: Un archivo único se abre directamente y distingue las horas de otoño.
# ==============================================================================
def write_table_csv(frame, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f'La salida ya existe: {path}')
    with TemporaryDirectory(prefix='.csv-', dir=path.parent) as tmp:
        folder = Path(tmp) / 'partes'
        writer = frame.coalesce(1).write.option('header', True).option('sep', ';')
        writer.option('timestampFormat', "yyyy-MM-dd'T'HH:mm:ssXXX").csv(str(folder))
        path.hardlink_to(next(folder.glob('part-*.csv')))


# ==============================================================================
# PASO 2: Representar los informes anidados en filas legibles
# QUÉ: Desplegar cada campo escalar con su ruta y su valor.
# POR QUÉ: Las métricas, matrices y recuentos quedan consultables en una hoja.
# ==============================================================================
def report_fields(value, prefix=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from report_fields(child, f'{prefix}.{key}' if prefix else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from report_fields(child, f'{prefix}[{index}]')
    else:
        yield prefix, value


# ==============================================================================
# PASO 3: Publicar la versión CSV de un informe JSON
# QUÉ: Crear un CSV campo/valor junto al JSON después de escribirlo.
# POR QUÉ: El lector puede consultar el informe y el pipeline puede recargarlo.
# ==============================================================================
def report_csv(path):
    path = Path(path)
    value = json.loads(path.read_text(encoding='utf-8'))
    target = path.with_suffix('.csv')
    temporary = target.with_name('.' + target.name + '.tmp')
    with temporary.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream, delimiter=';', lineterminator='\n')
        writer.writerow(['campo', 'valor'])
        writer.writerows(report_fields(value))
    temporary.replace(target)
