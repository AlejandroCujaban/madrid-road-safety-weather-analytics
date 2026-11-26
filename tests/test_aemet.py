"""Selección municipal, API, calendario y recuperación AEMET sin acceso a red."""
from datetime import date
from email.message import Message
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from aemet_geography import decimal_coordinate, geometry_position, validate_districts
from aemet_http import aemet_product, get_json, write_csv
from script_modules import load_script

stations = load_script('01.2-prepare_aemet_stations')
daily = load_script('01.3-download_aemet_daily')


# ==============================================================================
# PASO 1: Preparar polígonos sintéticos de 21 distritos
# QUÉ: Crear rectángulos pequeños sin copiar datos de personas o estaciones reales.
# POR QUÉ: Probar contención, exclusión y fronteras de forma determinista.
# ==============================================================================
def district_fixture():
    features = []
    for i in range(21):
        x, y = -3.9+(i % 7)*0.025, 40.1+(i // 7)*0.025
        ring = [[x, y], [x+0.025, y], [x+0.025, y+0.025], [x, y+0.025], [x, y]]
        features.append({'properties': {'COD_DIS': str(i+1), 'NOMBRE': f'Distrito {i+1}'},
                         'geometry': {'type': 'Polygon', 'coordinates': [ring]}})
    return {'type': 'FeatureCollection', 'features': features}


class GeographyTest(unittest.TestCase):
    def test_city_is_not_province(self):
        inventory = [dict(indicativo='S1', nombre='CENTRO SINTETICO', provincia='MADRID',
                          latitud='400700N', longitud='035300W'),
                     dict(indicativo='S2', nombre='MADRID FUERA', provincia='MADRID',
                          latitud='403000N', longitud='0033000W')]
        selected, audit = stations.classify_stations(inventory, district_fixture())
        self.assertEqual([r['indicativo'] for r in selected], ['S1'])
        self.assertEqual(selected[0]['cod_distrito'], 1)
        self.assertEqual(audit[1]['estado'], 'fuera_municipio')
        inventory[0]['longitud'] = '0035230W'
        with self.assertRaisesRegex(ValueError, 'revisión'):
            stations.classify_stations(inventory, district_fixture())

    def test_coordinates_holes_and_projection(self):
        self.assertAlmostEqual(decimal_coordinate('404943N', True), 40+49/60+43/3600)
        self.assertAlmostEqual(decimal_coordinate('0035300W'), -(3+53/60))
        self.assertAlmostEqual(decimal_coordinate('034040W'), -(3+40/60+40/3600))
        self.assertAlmostEqual(decimal_coordinate('034327W'), -(3+43/60+27/3600))
        with self.assertRaises(ValueError):
            decimal_coordinate('409943N', True)
        outer = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]
        hole = [[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]]
        polygon = {'type': 'MultiPolygon', 'coordinates': [[outer, hole]]}
        self.assertEqual(geometry_position((1.5, 1.5), polygon), 'fuera')
        self.assertEqual(geometry_position((3, 3), polygon), 'interior')
        self.assertEqual(geometry_position((0, 1), polygon), 'borde')
        invalid = district_fixture()
        invalid['features'][0]['geometry']['coordinates'][0][0] = [440000, 4480000]
        with self.assertRaises(ValueError):
            validate_districts(invalid)


class DownloadTest(unittest.TestCase):
    def test_windows_and_resume_manifest(self):
        windows = list(daily.month_windows(date(2020, 1, 31), date(2020, 3, 2)))
        self.assertEqual(windows[1], (date(2020, 2, 1), date(2020, 2, 29)))
        with TemporaryDirectory() as tmp:
            catalog = Path(tmp) / 'stations.csv'
            catalog.write_text('snapshot')
            args = SimpleNamespace(desde=date(2019, 1, 1), hasta=date(2026, 12, 31),
                                   estaciones=catalog, output=Path(tmp) / 'download')
            first = daily.prepare_manifest(args, ['S1'], today=date(2026, 11, 24))
            self.assertEqual(first['hasta_efectiva'], '2026-11-20')
            second = daily.prepare_manifest(args, ['S1'], today=date(2026, 11, 25))
            self.assertEqual(first, second)
            with self.assertRaises(ValueError):
                daily.prepare_manifest(args, ['S2'])

    def test_partial_download_resumes_without_changing_original_blocks(self):
        with TemporaryDirectory() as tmp, patch.object(daily, 'api_key', return_value='test-key'):
            root = Path(tmp)
            catalog = root / 'stations.csv'
            write_csv(catalog, [{'indicativo': s, 'cod_distrito': 1, 'estado': 'incluida'} for s in ('S1', 'S2')],
                      ['indicativo', 'cod_distrito', 'estado'])
            args = SimpleNamespace(estaciones=catalog, desde=date(2019, 1, 1), hasta=date(2019, 2, 28),
                                   output=root / 'download', pausa=2.0, timeout=45)
            first = {'estado': 200, 'datos': [{'indicativo': 'S1', 'fecha': '2019-01-01', 'prec': 'Ip'}], 'metadatos': {'campos': [{'id': 'fecha'}]}}
            with patch.object(daily, 'aemet_product', side_effect=[first, RuntimeError('network')]):
                with self.assertRaises(RuntimeError):
                    daily.download(args)
            cache = next((args.output / 'bloques').glob('*.json'))
            original = cache.read_bytes()
            self.assertFalse((args.output / 'diarios_estacion.csv').exists())
            empty = {'estado': 404, 'datos': [], 'metadatos': {}}
            with patch.object(daily, 'aemet_product', return_value=empty) as request:
                daily.download(args)
                self.assertEqual(request.call_count, 1)
                endpoint = request.call_args.args[0]
                self.assertIn('/estacion/S1,S2', endpoint)
                self.assertNotIn('todasestaciones', endpoint)
            self.assertEqual(cache.read_bytes(), original)
            self.assertIn('Ip', (args.output / 'diarios_estacion.csv').read_text())
            coverage = json.loads((args.output / 'cobertura.json').read_text())
            self.assertEqual(coverage['cobertura_por_estacion']['S2']['dias_sin_registro'], 59)

    def test_reject_foreign_station_duplicate_or_outside_date(self):
        valid = {'indicativo': 'S1', 'fecha': '2019-01-01'}
        for rows in ([valid, valid], [{**valid, 'indicativo': 'OUTSIDE'}], [{**valid, 'fecha': '2020-01-01'}]):
            with self.assertRaises(ValueError):
                daily.validate_records(rows, ['S1'], date(2019, 1, 1), date(2019, 1, 31))

    def test_product_links_never_receive_key_and_expired_data_is_not_empty(self):
        endpoint = {'estado': 200, 'datos': 'https://opendata.aemet.es/data',
                    'metadatos': 'https://opendata.aemet.es/meta'}
        with patch('aemet_http.get_json', side_effect=[endpoint, [], {'campos': [{'id': 'fecha'}, {'id': 'indicativo'}]}]) as request:
            self.assertEqual(aemet_product('/api/test', 'private-key')['estado'], 200)
            self.assertEqual(request.call_args_list[0].args[1], {'api_key': 'private-key'})
            self.assertEqual(len(request.call_args_list[1].args), 1)
        with patch('aemet_http.get_json', side_effect=[endpoint, {'estado': 404}, {}]):
            with self.assertRaises(ValueError):
                aemet_product('/api/test', 'private-key')

    def test_http_retry_and_error_redaction(self):
        headers = Message()
        headers['Content-Type'] = 'application/json; charset=utf-8'
        headers['Retry-After'] = '2'
        response = io.BytesIO(b'[]')
        response.headers = headers
        busy = HTTPError('https://example.test', 429, 'busy', headers, None)
        with patch('aemet_http.urlopen', side_effect=[busy, response]), patch('aemet_http.time.sleep') as sleep:
            self.assertEqual(get_json('https://example.test', pause=0), [])
            sleep.assert_any_call(2.0)
        forbidden = HTTPError('https://example.test', 403, 'private-key', headers, None)
        with patch('aemet_http.urlopen', side_effect=forbidden), patch('aemet_http.time.sleep'):
            with self.assertRaises(RuntimeError) as error:
                get_json('https://example.test', {'api_key': 'private-key'}, pause=0)
            self.assertNotIn('private-key', str(error.exception))

    def test_timeout_identifies_source_without_exposing_key(self):
        with patch('aemet_http.urlopen', side_effect=TimeoutError('private-key')), \
             patch('aemet_http.time.sleep'):
            with self.assertRaises(RuntimeError) as caught:
                get_json('https://example.test/?api_key=private-key', {'api_key': 'private-key'},
                         pause=0, attempts=2, timeout=3, source='AEMET: inventario')
            message = str(caught.exception)
            self.assertIn('AEMET: inventario', message)
            self.assertIn('tiempo de espera', message)
            self.assertIn('2 intentos', message)
            self.assertNotIn('private-key', message)

    def test_inventory_data_survives_metadata_timeout(self):
        envelope = {'estado': 200, 'datos': 'https://opendata.aemet.es/data',
                    'metadatos': 'https://opendata.aemet.es/meta'}
        records = [{'indicativo': 'S1'}]
        with TemporaryDirectory() as tmp:
            with patch('aemet_http.get_json', side_effect=[envelope, records, RuntimeError('timeout')]):
                with self.assertRaises(RuntimeError):
                    aemet_product('/api/test', 'private-key', cache_dir=tmp)
            with patch('aemet_http.get_json', side_effect=[envelope, {'campos': [{'id': 'fecha'}, {'id': 'indicativo'}]}]) as request:
                result = aemet_product('/api/test', 'private-key', cache_dir=tmp)
                self.assertEqual(request.call_count, 2)
                self.assertEqual(result['datos'], records)
            with patch('aemet_http.get_json') as request:
                self.assertEqual(aemet_product('/api/test', 'private-key', cache_dir=tmp), result)
                request.assert_not_called()

    def test_aemet_uses_httpsconnection_and_closes_it(self):
        from aemet_http import read_http_json
        headers = Message()
        headers['Content-Type'] = 'application/json; charset=utf-8'
        with patch('aemet_http.http.client.HTTPSConnection') as factory, patch('aemet_http.urlopen') as urllib:
            connection = factory.return_value
            response = connection.getresponse.return_value
            response.status, response.headers = 200, headers
            response.read.return_value = b'[]'
            self.assertEqual(read_http_json('https://opendata.aemet.es/opendata/test', {'api_key': 'test'}, 3), [])
            connection.request.assert_called_once_with('GET', '/opendata/test', headers={'api_key': 'test'})
            connection.close.assert_called_once()
            urllib.assert_not_called()
        with patch('aemet_http.http.client.HTTPSConnection') as factory:
            connection = factory.return_value
            connection.getresponse.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                read_http_json('https://opendata.aemet.es/test', {}, 3)
            connection.close.assert_called_once()

    def test_station_catalog_can_use_cached_inventory_with_pending_metadata(self):
        from aemet_http import product_folder, save_json
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / 'catalog'
            cache = root / '.catalog-fuentes'
            folder = product_folder(cache, stations.INVENTORY)
            records = [{'indicativo': 'S1', 'latitud': '400700N', 'longitud': '0035300W', 'provincia': 'MADRID'}]
            save_json(folder / 'datos.json', records)
            geo = root / 'districts.geojson'
            save_json(geo, district_fixture())
            args = SimpleNamespace(output=output, inventario=None, distritos=geo, pausa=2.0, timeout=3)
            with patch.object(stations, 'aemet_product') as api:
                stations.prepare(args)
                api.assert_not_called()
            report = json.loads((output / 'cobertura.json').read_text())
            self.assertEqual(report['metadatos_inventario'], 'pendientes')
            self.assertEqual(report['estaciones_seleccionadas'], 1)
            self.assertEqual(json.loads((folder / 'datos.json').read_text()), records)

    def test_daily_month_recovers_data_after_metadata_failure(self):
        from aemet_http import aemet_product as actual_product
        metadata = {'campos': [{'id': 'fecha'}, {'id': 'indicativo'}]}
        envelope = {'estado': 200, 'datos': 'https://opendata.aemet.es/month',
                    'metadatos': 'https://opendata.aemet.es/shared-metadata'}
        records = [{'fecha': '2019-01-01', 'indicativo': 'S1', 'prec': 'Ip'}]
        with TemporaryDirectory() as tmp, patch.object(daily, 'aemet_product', wraps=actual_product):
            args = SimpleNamespace(output=Path(tmp), pausa=0, timeout=1)
            with patch('aemet_http.get_json', side_effect=[envelope, records, RuntimeError('timeout')]):
                with self.assertRaises(RuntimeError):
                    daily.download_window(args, ['S1'], date(2019, 1, 1), date(2019, 1, 31), 'key')
            self.assertFalse((args.output / 'bloques/2019-01-01_2019-01-31.json').exists())
            with patch('aemet_http.get_json', side_effect=[envelope, metadata]) as request:
                rows, _ = daily.download_window(args, ['S1'], date(2019, 1, 1), date(2019, 1, 31), 'key')
                self.assertEqual(rows, records)
                self.assertEqual(request.call_count, 2)
            february = [{**records[0], 'fecha': '2019-02-01'}]
            with patch('aemet_http.get_json', side_effect=[envelope, february]) as request:
                daily.download_window(args, ['S1'], date(2019, 2, 1), date(2019, 2, 28), 'key')
                self.assertEqual(request.call_count, 2)

    def test_metadata_cache_does_not_mix_distinct_urls(self):
        from aemet_http import product_component, validate_component
        with TemporaryDirectory() as tmp:
            metadata = {'campos': [{'id': 'fecha'}]}
            with patch('aemet_http.get_json', return_value=metadata) as request:
                product_component('metadatos', 'https://opendata.aemet.es/v1', Path(tmp)/'first', 0, 1, 'diarios')
                product_component('metadatos', 'https://opendata.aemet.es/v2', Path(tmp)/'second', 0, 1, 'diarios')
                self.assertEqual(request.call_count, 2)
            for invalid in ({}, {'estado': 404}, {'campos': []}):
                with self.assertRaises(ValueError):
                    validate_component('metadatos', invalid)
