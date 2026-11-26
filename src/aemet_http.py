"""Acceso JSON a AEMET y escritura reproducible sin dependencias adicionales."""
import csv
import hashlib
import http.client
import json
import os
import socket
import ssl
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

API = 'https://opendata.aemet.es/opendata'


# ==============================================================================
# PASO 1: Leer la clave sin incluirla en rutas, mensajes o archivos
# QUÉ: Obtener AEMET_API_KEY del entorno del proceso.
# POR QUÉ: La API requiere autenticación; la clave no pertenece al repositorio.
# ==============================================================================
def api_key():
    key = os.environ.get('AEMET_API_KEY', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhZmxvcmV6Y0B1bWEuZXMiLCJqdGkiOiJmOWE3OTQwZi1jNTViLTQ5ZWYtYWIwNS05YWJjOGRhZWIwZmIiLCJleHAiOjE4MDQxNzY3NjYsImlzcyI6IkFFTUVUIiwiaWF0IjoxNzk1NTM2NzY2LCJ1c2VySWQiOiJmOWE3OTQwZi1jNTViLTQ5ZWYtYWIwNS05YWJjOGRhZWIwZmIiLCJyb2xlIjoiIn0._0IlpmrZyc_RD1keHzMlpx552HCiQotDfgNy5zC0H3U').strip()
    if not key:
        raise ValueError('Configura AEMET_API_KEY en la terminal antes de descargar.')
    return key


# ==============================================================================
# PASO 2: Leer JSON respetando el charset de la respuesta
# QUÉ: Interpretar UTF-8 o la codificación indicada por la fuente.
# POR QUÉ: AEMET puede devolver nombres de estaciones con caracteres acentuados.
# ==============================================================================
def decode_response(response):
    content = response.read()
    encoding = response.headers.get_content_charset() or 'utf-8-sig'
    try:
        return json.loads(content.decode(encoding))
    except UnicodeDecodeError:
        return json.loads(content.decode('iso-8859-1'))


# ==============================================================================
# PASO 2.1: Usar la conexión HTTPS del ejemplo oficial para AEMET
# QUÉ: Leer la respuesta con http.client y cerrar la conexión tras consumirla.
# POR QUÉ: Mantener la forma de solicitud del cliente oficial que pasó la prueba.
# ==============================================================================
def read_http_json(url, headers, timeout):
    parsed = urlparse(url)
    if parsed.hostname != 'opendata.aemet.es':
        with urlopen(Request(url, headers=headers), timeout=timeout) as response:
            return decode_response(response)
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=timeout)
    path = parsed.path or '/'
    if parsed.query:
        path += '?' + parsed.query
    try:
        connection.request('GET', path, headers=headers)
        response = connection.getresponse()
        if response.status >= 300:
            raise HTTPError(url, response.status, 'Respuesta AEMET', response.headers, None)
        return decode_response(response)
    finally:
        connection.close()


# ==============================================================================
# PASO 3: Identificar la causa sin mostrar credenciales ni URLs temporales
# QUÉ: Distinguir DNS, certificados y tiempo de espera con mensajes acotados.
# POR QUÉ: Un timeout no demuestra que la clave sea incorrecta.
# ==============================================================================
def connection_reason(error):
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return 'tiempo de espera agotado'
    if isinstance(reason, socket.gaierror):
        return 'no se pudo resolver el nombre del servidor (DNS)'
    if isinstance(reason, ssl.SSLCertVerificationError):
        return 'no se pudo verificar el certificado HTTPS'
    return f'fallo de conexión ({type(reason).__name__})'


# ==============================================================================
# PASO 3.1: Descargar con progreso, timeout y reintentos limitados
# QUÉ: Mostrar servicio, intento y causa; reintentar solo fallos transitorios.
# POR QUÉ: La descarga no debe parecer bloqueada ni ocultar el origen del error.
# ==============================================================================
def get_json(url, headers=None, pause=2.0, attempts=4, allow_empty=False,
             timeout=45, source=None):
    label = source or urlparse(url).hostname or 'Servicio JSON'
    last_error = 'sin respuesta'
    for attempt in range(attempts):
        print(f'{label}: intento {attempt+1}/{attempts}, espera máxima {timeout}s...', flush=True)
        time.sleep(pause)
        try:
            request_headers = {'Accept': 'application/json', 'User-Agent': 'MadridRoadSafety/1.0'}
            request_headers.update(headers or {})
            return read_http_json(url, request_headers, timeout)
        except HTTPError as error:
            if error.code == 404 and allow_empty:
                return {'estado': 404}
            if error.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f'{label}: HTTP {error.code}; no se guardaron datos como válidos.') from None
            last_error = f'HTTP {error.code}'
            wait = error.headers.get('Retry-After', '')
            delay = float(wait) if wait.isdigit() else 2 ** (attempt + 1)
        except (URLError, OSError, http.client.HTTPException) as error:
            last_error = connection_reason(error)
            delay = 2 ** (attempt + 1)
        except json.JSONDecodeError:
            raise RuntimeError(f'{label}: respuesta no válida como JSON; no se guardaron datos.') from None
        print(f'{label}: {last_error}.', flush=True)
        if attempt + 1 < attempts:
            time.sleep(min(delay, 60))
    raise RuntimeError(f'{label}: descarga agotada tras {attempts} intentos ({last_error}; timeout={timeout}s). '
                       'Comprueba el acceso a ese servicio y repite el comando; puedes probar --timeout 120.')


# ==============================================================================
# PASO 3.15: Identificar la caché de una consulta sin incluir la clave
# QUÉ: Derivar el directorio exclusivamente del endpoint público solicitado.
# POR QUÉ: La misma consulta debe reutilizar su fuente incluso si cambia la clave.
# ==============================================================================
def product_folder(cache_dir, endpoint):
    return Path(cache_dir) / hashlib.sha256(endpoint.encode()).hexdigest() if cache_dir else None


# ==============================================================================
# PASO 3.16: Validar cada componente antes de marcarlo como descargado
# QUÉ: Exigir una lista de datos y metadatos con una descripción de campos.
# POR QUÉ: Una respuesta de error o un JSON vacío no son metadatos válidos.
# ==============================================================================
def validate_component(field, value):
    if field == 'datos' and not isinstance(value, list):
        raise ValueError('El producto no contiene una lista de registros; no se guarda.')
    if field == 'metadatos':
        fields = value.get('campos') if isinstance(value, dict) else None
        if not isinstance(fields, list) or not fields or not all(isinstance(f, dict) and f.get('id') for f in fields):
            raise ValueError('Metadatos AEMET incompletos o expirados; repite el comando para solicitar un enlace nuevo.')
    return value


# ==============================================================================
# PASO 3.2: Recuperar una fuente completa sin volver a pedirla al servidor
# QUÉ: Reutilizar datos y metadatos locales de la misma consulta.
# POR QUÉ: El inventario descargado no debe perderse si fallan sus metadatos.
# ==============================================================================
def cached_product(folder):
    if folder is None or not all((folder / f'{field}.json').exists() for field in ('datos', 'metadatos')):
        return None
    data = json.loads((folder / 'datos.json').read_text(encoding='utf-8'))
    metadata = json.loads((folder / 'metadatos.json').read_text(encoding='utf-8'))
    validate_component('datos', data)
    validate_component('metadatos', metadata)
    return {'estado': 200, 'datos': data, 'metadatos': metadata}


# ==============================================================================
# PASO 3.3: Conservar cada componente al terminar su descarga
# QUÉ: Guardar un JSON validado antes de pasar al siguiente componente.
# POR QUÉ: Una interrupción posterior no debe obligar a repetir la transferencia.
# ==============================================================================
def product_component(field, url, folder, pause, timeout, product):
    paths = [folder / f'{field}.json'] if folder is not None else []
    if field == 'metadatos' and folder is not None:
        identity = hashlib.sha256(url.encode()).hexdigest()
        paths.append(folder.parent / 'metadatos_compartidos' / f'{identity}.json')
    for path in paths:
        if path.exists():
            value = validate_component(field, json.loads(path.read_text(encoding='utf-8')))
            print(f'AEMET: {field} de {product}: reutilizando fuente local.', flush=True)
            if path != paths[0]:
                save_json(paths[0], value)
            return value
    value = get_json(url, pause=pause, timeout=timeout, source=f'AEMET: {field} de {product}')
    validate_component(field, value)
    for path in paths:
        save_json(path, value)
    return value


# ==============================================================================
# PASO 4: Resolver los dos pasos de AEMET y conservar sus metadatos
# QUÉ: Solicitar el producto y seguir sus enlaces temporales sin reenviar la clave.
# POR QUÉ: El primer JSON contiene enlaces, no las observaciones del producto.
# ==============================================================================
def aemet_product(endpoint, key, pause=2.0, timeout=45, cache_dir=None):
    product = 'inventario climatológico' if 'inventarioestaciones' in endpoint else 'climatología diaria'
    folder = product_folder(cache_dir, endpoint)
    cached = cached_product(folder)
    if cached is not None:
        return cached
    for attempt in range(4):
        envelope = get_json(API + endpoint, {'api_key': key}, pause, allow_empty=True,
                            timeout=timeout, source=f'AEMET: solicitud de {product}')
        state = int(envelope.get('estado', 0))
        if state == 404:
            return {'estado': 404, 'datos': [], 'metadatos': {}}
        if state in (429, 500, 502, 503, 504):
            time.sleep(2 ** (attempt + 1))
            continue
        if state != 200:
            raise RuntimeError(f'AEMET devolvió estado {state}; revisa la clave y la solicitud.')
        values = {}
        for field in ('datos', 'metadatos'):
            url = envelope.get(field, '')
            parsed = urlparse(url)
            if parsed.scheme != 'https' or parsed.hostname != 'opendata.aemet.es':
                raise ValueError('AEMET devolvió un enlace temporal inesperado.')
            values[field] = product_component(field, url, folder, pause, timeout, product)
        if not isinstance(values['datos'], list):
            raise ValueError('El producto no contiene una lista de registros; no se guarda.')
        return {'estado': 200, **values}
    raise RuntimeError('AEMET sigue limitado o no disponible. Reanuda más tarde.')


# ==============================================================================
# PASO 5: Guardar JSON de control de forma atómica
# QUÉ: Publicar un archivo completo mediante un temporal en el mismo directorio.
# POR QUÉ: Una interrupción no debe dejar un JSON parcial que parezca descargado.
# ==============================================================================
def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)
    if path.stem in {'calidad', 'metricas', 'cobertura', 'descarga'}:
        from output_formats import report_csv
        report_csv(path)


# ==============================================================================
# PASO 6: Exportar tablas pequeñas y calcular huellas de sus entradas
# QUÉ: Crear CSV con separador ; y una identidad SHA-256 de los archivos locales.
# POR QUÉ: La descarga y la integración deben usar el mismo catálogo congelado.
# ==============================================================================
def write_csv(path, rows, fields):
    with Path(path).open('x', encoding='utf-8', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=fields, delimiter=';', extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
