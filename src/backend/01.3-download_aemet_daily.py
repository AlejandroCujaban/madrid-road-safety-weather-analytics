"""Descarga diarios AEMET 2019–2026 exclusivamente de las estaciones de Madrid."""
import argparse
from collections import Counter
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from aemet_http import aemet_product, api_key, fingerprint, save_json, validate_component, write_csv

ROOT = Path(__file__).resolve().parents[2]


# ==============================================================================
# PASO 1: Dividir fechas en meses sin solapamientos
# QUÉ: Solicitar como máximo un mes natural por petición, con extremos inclusivos.
# POR QUÉ: Las solicitudes pequeñas son reanudables y evitan rangos excesivos.
# ==============================================================================
def month_windows(start, end):
    while start <= end:
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        last = min(end, next_month - timedelta(days=1))
        yield start, last
        start = last + timedelta(days=1)


# ==============================================================================
# PASO 2: Verificar el catálogo municipal antes de pedir observaciones
# QUÉ: Leer exclusivamente los indicativos seleccionados en 01.2.
# POR QUÉ: Nunca se consulta el endpoint de diarios de todas las estaciones del país.
# ==============================================================================
def station_ids(path):
    with path.open(encoding='utf-8', newline='') as source:
        rows = list(csv.DictReader(source, delimiter=';'))
    identifiers = [row['indicativo'] for row in rows]
    if not identifiers or len(identifiers) != len(set(identifiers)):
        raise ValueError('El catálogo debe contener indicativos únicos y al menos una estación.')
    for row in rows:
        if row['estado'] != 'incluida' or not 1 <= int(row['cod_distrito']) <= 21:
            raise ValueError('El catálogo contiene estaciones no asignadas a Madrid.')
        if not row['indicativo'].isalnum():
            raise ValueError('Indicativo AEMET no válido.')
    return sorted(identifiers)


# ==============================================================================
# PASO 3: Congelar el periodo y el catálogo para reanudar la misma descarga
# QUÉ: Acotar fechas futuras y dejar cuatro días de margen de publicación.
# POR QUÉ: 2026 puede ser parcial; una reanudación no debe cambiar de periodo.
# ==============================================================================
def prepare_manifest(args, identifiers, today=None):
    requested = {'desde': str(args.desde), 'hasta_solicitada': str(args.hasta),
                 'catalogo_sha256': fingerprint(args.estaciones), 'indicativos': identifiers}
    path = args.output / 'descarga.json'
    if path.exists():
        manifest = json.loads(path.read_text(encoding='utf-8'))
        if any(manifest.get(key) != value for key, value in requested.items()):
            raise ValueError('El periodo o catálogo difieren de la descarga guardada. Usa otro --output.')
        return manifest
    if args.output.exists():
        raise ValueError('El directorio existe sin manifiesto de descarga. Usa otro --output.')
    today = today or datetime.now(ZoneInfo('Europe/Madrid')).date()
    end = min(args.hasta, today - timedelta(days=4))
    if end < args.desde:
        raise ValueError('No hay días publicables dentro del periodo solicitado.')
    manifest = {**requested, 'hasta_efectiva': str(end), 'fuente': 'AEMET OpenData',
                'aviso': 'Instantánea reanudable. Para ampliar o refrescar la cobertura usa otro directorio.'}
    save_json(path, manifest)
    return manifest


# ==============================================================================
# PASO 4: Validar el contenido de cada respuesta antes de guardarlo
# QUÉ: Exigir estación y fecha solicitadas y una sola observación por estación-día.
# POR QUÉ: Un error del servicio no debe introducir estaciones externas o duplicados.
# ==============================================================================
def validate_records(records, identifiers, start, end):
    keys = set()
    for record in records:
        key = (str(record['indicativo']), record['fecha'])
        day = date.fromisoformat(record['fecha'])
        if key[0] not in identifiers or not start <= day <= end or key in keys:
            raise ValueError('Respuesta con estaciones, fechas o claves fuera de lo solicitado.')
        keys.add(key)
    return records


# ==============================================================================
# PASO 5: Descargar o reutilizar un bloque completo
# QUÉ: Pedir solo los indicativos municipales y guardar datos y metadatos originales.
# POR QUÉ: Una interrupción deja los bloques terminados listos para reanudarse.
# ==============================================================================
def download_window(args, identifiers, start, end, key):
    path = args.output / 'bloques' / f'{start}_{end}.json'
    if path.exists():
        product = json.loads(path.read_text(encoding='utf-8'))
    else:
        endpoint = (f'/api/valores/climatologicos/diarios/datos/fechaini/{start}T00:00:00UTC'
                    f'/fechafin/{end}T23:59:59UTC/estacion/{",".join(identifiers)}')
        product = aemet_product(endpoint, key, args.pausa, args.timeout, cache_dir=args.output / '.fuentes')
        if product['estado'] == 200:
            validate_component('metadatos', product['metadatos'])
        validate_records(product['datos'], identifiers, start, end)
        save_json(path, product)
    if product.get('estado') not in (200, 404) or not isinstance(product.get('datos'), list):
        raise ValueError('Bloque incompleto o no reconocido. Usa otra descarga para revisar las fuentes.')
    if product['estado'] == 200:
        validate_component('metadatos', product['metadatos'])
    return validate_records(product['datos'], identifiers, start, end), path.name


# ==============================================================================
# PASO 6: Exportar las observaciones sin convertir ausencia o Ip en cero
# QUÉ: Mantener todos los campos publicados y resumir cobertura por estación.
# POR QUÉ: La limpieza numérica debe ser explícita y posterior a la descarga original.
# ==============================================================================
def export_download(args, manifest, records, files):
    keys = [(row['indicativo'], row['fecha']) for row in records]
    if len(keys) != len(set(keys)):
        raise ValueError('La descarga completa tiene claves estación-día repetidas.')
    fields = sorted({key for row in records for key in row} | {'indicativo', 'fecha'})
    ordered = sorted(records, key=lambda r: (r['fecha'], r['indicativo']))
    days = (date.fromisoformat(manifest['hasta_efectiva']) - args.desde).days + 1
    coverage = Counter(row['indicativo'] for row in records)
    report = {**manifest, 'filas': len(records), 'bloques': files,
              'cobertura_por_estacion': {code: {'dias_con_registro': coverage[code],
                  'dias_sin_registro': days-coverage[code]} for code in manifest['indicativos']},
              'nota': 'Un registro puede tener variables ausentes. Sin registro no significa precipitación cero.',
              'completa': True}
    with TemporaryDirectory(prefix='.exportacion-', dir=args.output) as directory:
        path = Path(directory) / 'diarios_estacion.csv'
        write_csv(path, ordered, fields)
        path.replace(args.output / path.name)
    save_json(args.output / 'cobertura.json', report)
    print(json.dumps(report['cobertura_por_estacion'], indent=2, ensure_ascii=False))
    print(f'Filas estación-día: {len(records)}. CSV: {args.output / "diarios_estacion.csv"}')


# ==============================================================================
# PASO 7: Recorrer el periodo y publicar únicamente al completar los bloques
# QUÉ: Reutilizar la misma instantánea y omitir una exportación ya terminada.
# POR QUÉ: Las repeticiones no deben cambiar los archivos originales descargados.
# ==============================================================================
def download(args):
    identifiers = station_ids(args.estaciones)
    key = api_key()
    manifest = prepare_manifest(args, identifiers)
    if (args.output / 'cobertura.json').exists() and (args.output / 'diarios_estacion.csv').exists():
        print(f'La descarga ya está completa: {args.output}. Usa otro --output para refrescarla.')
        return
    records, files = [], []
    for start, end in month_windows(args.desde, date.fromisoformat(manifest['hasta_efectiva'])):
        rows, filename = download_window(args, identifiers, start, end, key)
        records.extend(rows)
        files.append(filename)
        print(f'{start} → {end}: {len(rows)} registros estación-día', flush=True)
    export_download(args, manifest, records, files)


# ==============================================================================
# PASO 8: Ejecutar la descarga desde la raíz
# QUÉ: Mantener el rango 2019–2026 y permitir pruebas con un periodo pequeño.
# POR QUÉ: La API key procede del entorno y nunca de un argumento del comando.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--estaciones', type=Path, default=ROOT / 'data/aemet/01-estaciones/estaciones_madrid.csv')
    parser.add_argument('--desde', type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument('--hasta', type=date.fromisoformat, default=date(2026, 12, 31))
    parser.add_argument('--pausa', type=float, default=2.0)
    parser.add_argument('--timeout', type=int, default=45, help='Segundos máximos de espera por conexión')
    parser.add_argument('--output', type=Path, default=ROOT / 'data/aemet/02-diarios')
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error('El timeout debe ser al menos 1 segundo.')
    if not date(2019, 1, 1) <= args.desde <= args.hasta <= date(2026, 12, 31) or args.pausa < 2:
        parser.error('Selecciona fechas ordenadas entre 2019 y 2026 y pausa >= 2 segundos.')
    try:
        download(args)
    except (ValueError, RuntimeError, FileNotFoundError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
