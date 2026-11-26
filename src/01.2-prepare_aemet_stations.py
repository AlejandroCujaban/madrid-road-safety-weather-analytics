"""Selecciona estaciones climatológicas AEMET dentro del municipio de Madrid."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from aemet_geography import locate_station, validate_districts
from aemet_http import aemet_product, api_key, get_json, product_folder, save_json, write_csv

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = '/api/valores/climatologicos/inventarioestaciones/todasestaciones'
DISTRICTS = ('https://services-eu1.arcgis.com/UrtTdLP2PYSxwtI6/arcgis/rest/services/'
             'L%C3%ADmites_administrativos_oficiales_del_Ayuntamiento_de_Madrid/FeatureServer/2/query?'
             + urlencode({'where': '1=1', 'outFields': 'COD_DIS,NOMBRE', 'outSR': '4326',
                          'returnGeometry': 'true', 'f': 'geojson'}))
FIELDS = ['indicativo', 'nombre', 'provincia', 'altitud', 'latitud', 'longitud',
          'cod_distrito', 'distrito', 'estado']


# ==============================================================================
# PASO 0: Recuperar el inventario original que ya se descargó
# QUÉ: Leer los datos guardados aunque falten sus metadatos descriptivos.
# POR QUÉ: Para ubicar estaciones bastan sus coordenadas validadas; no se inventa
# el contenido de los metadatos ausentes ni se alteran los datos originales.
# ==============================================================================
def cached_inventory(cache):
    folder = product_folder(cache, INVENTORY)
    data_path = folder / 'datos.json'
    if not data_path.exists():
        return None
    inventory = json.loads(data_path.read_text(encoding='utf-8'))
    if not isinstance(inventory, list) or not inventory:
        raise ValueError('La caché no contiene un inventario válido.')
    metadata_path = folder / 'metadatos.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.exists() else {}
    print(f'Inventario recuperado de caché: {len(inventory)} estaciones.', flush=True)
    if not metadata:
        print('Metadatos descriptivos del inventario pendientes; se registrará en cobertura.json.', flush=True)
    return {'estado': 200, 'datos': inventory, 'metadatos': metadata}


# ==============================================================================
# PASO 1: Cargar el inventario y los polígonos oficiales
# QUÉ: Descargar las fuentes o reutilizar copias locales explícitas.
# POR QUÉ: Un filtro por provincia o por el nombre de la estación no delimita Madrid.
# ==============================================================================
def read_sources(args):
    if args.inventario:
        inventory = json.loads(args.inventario.read_text(encoding='utf-8-sig'))
        product = inventory if isinstance(inventory, dict) else {'datos': inventory, 'metadatos': {}}
    else:
        cache = args.output.parent / ('.' + args.output.name + '-fuentes')
        product = cached_inventory(cache)
        if product is None:
            product = aemet_product(INVENTORY, api_key(), args.pausa, args.timeout, cache_dir=cache)
    if not product.get('datos'):
        raise ValueError('El inventario AEMET no contiene estaciones.')
    geojson = (json.loads(args.distritos.read_text(encoding='utf-8-sig')) if args.distritos
               else get_json(DISTRICTS, pause=args.pausa, timeout=args.timeout,
                             source='Cartografía de distritos de Madrid'))
    return product, geojson


# ==============================================================================
# PASO 2: Asignar cada estación y auditar las exclusiones
# QUÉ: Exigir indicativos únicos y contención inequívoca en un distrito.
# POR QUÉ: Duplicar o asignar por proximidad una estación sesgaría la meteorología.
# ==============================================================================
def classify_stations(inventory, geojson):
    features = validate_districts(geojson)
    identifiers = [str(s['indicativo']) for s in inventory]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError('El inventario contiene indicativos duplicados.')
    rows = [locate_station(station, features) for station in inventory]
    selected = [row for row in rows if row['estado'] == 'incluida']
    pending = [r['indicativo'] for r in rows if r['estado'] == 'limite_ambiguo'
               or (str(r['provincia']).upper() == 'MADRID' and r['estado'] == 'coordenadas_invalidas')]
    if pending:
        raise ValueError(f'Estaciones pendientes de revisión geográfica: {pending}. No se publica una selección incompleta.')
    if not selected:
        raise ValueError('No hay estaciones dentro del municipio de Madrid.')
    return sorted(selected, key=lambda r: r['indicativo']), rows


# ==============================================================================
# PASO 3: Publicar un catálogo independiente con sus fuentes y cobertura espacial
# QUÉ: Guardar coordenadas, distritos y exclusiones sin tocar la red municipal.
# POR QUÉ: El mapa de estaciones AEMET no debe reemplazar config/districts.json.
# ==============================================================================
def prepare(args):
    if args.output.exists():
        raise FileExistsError(f'La salida ya existe: {args.output}. Usa otro --output.')
    product, geojson = read_sources(args)
    selected, audit = classify_stations(product['datos'], geojson)
    covered = sorted({row['cod_distrito'] for row in selected})
    report = {'fuente': 'AEMET OpenData', 'inventario_endpoint': INVENTORY,
              'metadatos_inventario': 'disponibles' if product.get('metadatos') else 'pendientes',
              'cartografia_url': DISTRICTS, 'crs': 'EPSG:4326',
              'consulta_utc': datetime.now(timezone.utc).isoformat(),
              'ambito': 'Municipio de Madrid, no provincia ni Comunidad de Madrid',
              'estaciones_seleccionadas': len(selected), 'distritos_con_estacion': covered,
              'distritos_sin_estacion': sorted(set(range(1, 22)) - set(covered)),
              'clasificacion_inventario': dict(Counter(r['estado'] for r in audit)),
              'limite_historico': 'Inventario disponible en la fecha de consulta. No garantiza todas las estaciones cerradas ni posiciones históricas; las series no publicadas deben solicitarse a AEMET.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.estaciones-aemet-', dir=args.output.parent) as temporary:
        staging = Path(temporary) / 'catalogo'
        staging.mkdir()
        save_json(staging / 'inventario_original.json', product)
        save_json(staging / 'distritos_wgs84.geojson', geojson)
        write_csv(staging / 'estaciones_madrid.csv', selected, FIELDS)
        write_csv(staging / 'clasificacion_inventario.csv', audit, FIELDS)
        save_json(staging / 'cobertura.json', report)
        staging.rename(args.output)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f'Estaciones seleccionadas (ejemplo): {selected[:3]}')


# ==============================================================================
# PASO 4: Ejecutar la subfase geográfica desde la raíz
# QUÉ: Permitir fuentes locales y un destino independiente por revisión.
# POR QUÉ: Las descargas originales y las asignaciones anteriores se conservan.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventario', type=Path, help='Inventario JSON local de AEMET, opcional')
    parser.add_argument('--distritos', type=Path, help='GeoJSON oficial de distritos en WGS84, opcional')
    parser.add_argument('--pausa', type=float, default=2.0)
    parser.add_argument('--timeout', type=int, default=45, help='Segundos máximos de espera por conexión')
    parser.add_argument('--output', type=Path, default=ROOT / 'data/aemet/01-estaciones')
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error('El timeout debe ser al menos 1 segundo.')
    if args.pausa < 2:
        parser.error('Usa una pausa de al menos 2 segundos entre conexiones.')
    try:
        prepare(args)
    except (ValueError, RuntimeError, FileExistsError, FileNotFoundError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
