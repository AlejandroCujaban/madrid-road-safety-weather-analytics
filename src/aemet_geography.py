"""Asignación explícita de estaciones AEMET a polígonos WGS84 de Madrid."""
import re


# ==============================================================================
# PASO 1: Convertir las coordenadas compactas de AEMET
# QUÉ: Convertir DDMMSSN y longitudes DDMMSSW o DDDMMSSW a grados con signo.
# POR QUÉ: Las coordenadas del inventario no son números decimales directamente.
# ==============================================================================
def decimal_coordinate(value, latitude=False):
    digits_pattern = r'\d{6}' if latitude else r'\d{6,7}'
    match = re.fullmatch(rf'({digits_pattern})([NSEW])', str(value).strip().upper())
    if not match:
        raise ValueError('Coordenada AEMET inválida.')
    digits, hemisphere = match.groups()
    if hemisphere not in ('NS' if latitude else 'EW'):
        raise ValueError('Hemisferio incompatible con la coordenada.')
    degrees, minutes, seconds = int(digits[:-4]), int(digits[-4:-2]), int(digits[-2:])
    limit = 90 if latitude else 180
    if minutes >= 60 or seconds >= 60 or degrees > limit or (degrees == limit and (minutes or seconds)):
        raise ValueError('Coordenada fuera de rango.')
    result = degrees + minutes / 60 + seconds / 3600
    return -result if hemisphere in 'SW' else result


# ==============================================================================
# PASO 2: Distinguir el interior del borde de un anillo
# QUÉ: Aplicar ray casting sobre longitud y latitud y detectar puntos en segmentos.
# POR QUÉ: Una estación sobre un límite requiere revisión, no una elección arbitraria.
# ==============================================================================
def ring_position(point, ring):
    x, y = point
    inside = False
    for first, second in zip(ring, ring[1:]):
        x1, y1 = first[:2]
        x2, y2 = second[:2]
        cross = (x-x1)*(y2-y1) - (y-y1)*(x2-x1)
        on_segment = min(x1, x2)-1e-10 <= x <= max(x1, x2)+1e-10 and min(y1, y2)-1e-10 <= y <= max(y1, y2)+1e-10
        if abs(cross) <= 1e-12 and on_segment:
            return 'borde'
        if (y1 > y) != (y2 > y) and x < (x2-x1)*(y-y1)/(y2-y1)+x1:
            inside = not inside
    return 'interior' if inside else 'fuera'


# ==============================================================================
# PASO 3: Respetar huecos e islas de Polygon y MultiPolygon
# QUÉ: Clasificar un punto sin asumir que todo polígono es un rectángulo.
# POR QUÉ: La selección del municipio debe basarse en límites administrativos reales.
# ==============================================================================
def geometry_position(point, geometry):
    kind, coordinates = geometry['type'], geometry['coordinates']
    if kind not in ('Polygon', 'MultiPolygon'):
        raise ValueError('Solo se admiten polígonos GeoJSON.')
    polygons = [coordinates] if kind == 'Polygon' else coordinates
    for rings in polygons:
        outer = ring_position(point, rings[0])
        holes = [ring_position(point, ring) for ring in rings[1:]]
        if outer == 'borde' or 'borde' in holes:
            return 'borde'
        if outer == 'interior' and 'interior' not in holes:
            return 'interior'
    return 'fuera'


# ==============================================================================
# PASO 4: Verificar la cartografía antes de asignar estaciones
# QUÉ: Exigir 21 distritos distintos y coordenadas geográficas de Madrid.
# POR QUÉ: Confundir UTM con WGS84 produciría un catálogo aparentemente vacío.
# ==============================================================================
def validate_districts(geojson):
    features = geojson.get('features', [])
    codes = [int(f['properties']['COD_DIS']) for f in features]
    if len(codes) != 21 or set(codes) != set(range(1, 22)):
        raise ValueError('La cartografía debe contener los 21 distritos sin duplicados.')
    prepared = []
    for feature in features:
        geometry = feature['geometry']
        if geometry['type'] not in ('Polygon', 'MultiPolygon'):
            raise ValueError('Cartografía sin polígonos.')
        polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']
        for rings in polygons:
            for ring in rings:
                if len(ring) < 4 or ring[0][:2] != ring[-1][:2]:
                    raise ValueError('Anillo GeoJSON abierto o incompleto.')
                if any(not (-5 < p[0] < -3 and 39 < p[1] < 42) for p in ring):
                    raise ValueError('Se requiere cartografía WGS84 de Madrid (longitud, latitud).')
        points = [p for rings in polygons for ring in rings for p in ring]
        bbox = (min(p[0] for p in points), min(p[1] for p in points),
                max(p[0] for p in points), max(p[1] for p in points))
        prepared.append({**feature, '_bbox': bbox})
    return prepared


# ==============================================================================
# PASO 5: Asignar por contención, nunca por nombre o proximidad
# QUÉ: Conservar las estaciones dentro de un único distrito y registrar exclusiones.
# POR QUÉ: Provincia Madrid y municipio Madrid no son el mismo ámbito.
# ==============================================================================
def locate_station(station, features):
    result = {'indicativo': str(station['indicativo']), 'nombre': station.get('nombre', ''),
              'provincia': station.get('provincia', ''), 'altitud': station.get('altitud', '')}
    try:
        latitude = decimal_coordinate(station.get('latitud'), latitude=True)
        longitude = decimal_coordinate(station.get('longitud'))
    except ValueError:
        return {**result, 'estado': 'coordenadas_invalidas'}
    result.update(latitud=latitude, longitud=longitude)
    matches, borders = [], []
    for feature in features:
        left, bottom, right, top = feature['_bbox']
        if not (left-1e-10 <= longitude <= right+1e-10 and bottom-1e-10 <= latitude <= top+1e-10):
            continue
        position = geometry_position((longitude, latitude), feature['geometry'])
        if position == 'interior':
            matches.append(feature['properties'])
        if position == 'borde':
            borders.append(feature['properties'])
    if borders or len(matches) > 1:
        return {**result, 'estado': 'limite_ambiguo'}
    if not matches:
        return {**result, 'estado': 'fuera_municipio'}
    return {**result, 'estado': 'incluida', 'cod_distrito': int(matches[0]['COD_DIS']),
            'distrito': matches[0]['NOMBRE']}
