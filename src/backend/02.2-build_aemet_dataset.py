"""Genera un dataset AEMET diario independiente con los accidentes existentes."""
import argparse
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession, functions as F

from accidents import consolidate_accidents
from aemet_daily import KEYS, VALUES, district_daily, join_accidents, make_daily_panel
from aemet_http import fingerprint, save_json
from reading import read_csv
from project_paths import AEMET_DAILY
from output_formats import write_table_csv

ROOT = Path(__file__).resolve().parents[2]


# ==============================================================================
# PASO 1: Leer las fuentes nuevas y reutilizar la consolidación aceptada
# QUÉ: Preparar accidentes sin la meteorología municipal y observar el esquema.
# POR QUÉ: No se reabre la deduplicación ni se mezclan las dos fuentes de clima.
# ==============================================================================
def load_sources(spark, args):
    raw = read_csv(spark, str(ROOT / 'data/accidentes/accidentes-*.csv'))
    accidents, invalid = consolidate_accidents(raw)
    if invalid.limit(1).count():
        raise ValueError('Hay filas sin expediente; no se puede preservar la consolidación.')
    accidents = accidents.select('num_expediente', 'fecha_accidente', 'hora',
                                 F.col('cod_distrito').cast('int').alias('cod_distrito'), 'distrito')
    accidents.printSchema()
    stations = spark.read.option('header', True).option('sep', ';').csv(str(args.estaciones))
    daily = spark.read.option('header', True).option('sep', ';').csv(str(args.diarios))
    daily.printSchema()
    weather = district_daily(daily, stations).persist()
    config = json.loads((ROOT / 'config/districts.json').read_text())
    rows = [(int(code), name) for code, name in config['distritos'].items()]
    districts = spark.createDataFrame(rows, 'cod_distrito int, distrito string')
    return accidents, weather, districts


# ==============================================================================
# PASO 2: Describir cobertura y decisiones sin imprimir datos personales
# QUÉ: Contar positivas, negativas y nulos por variable en el panel diario.
# POR QUÉ: Un distrito sin estación no debe parecer un distrito sin lluvia.
# ==============================================================================
def summarize(panel, joined, included, args):
    counters = [F.count('*').alias('casillas'), F.sum('label').alias('positivas'),
                F.count_if(F.col('label') == 0).alias('negativas'),
                F.count_if(F.coalesce(*VALUES).isNull()).alias('sin_meteorologia')]
    counters.extend(F.count_if(F.col(name).isNull()).alias(name) for name in VALUES)
    result = panel.agg(*counters).first().asDict()
    nulls = {}
    for name in VALUES:
        count = result.pop(name)
        nulls[name] = {'filas': count, 'proporcion': count / result['casillas']}
    result['nulos_por_variable'] = nulls
    result.update(filas_accidentes=joined.count(), accidentes_incluidos_panel=included,
                  desde=str(args.desde), hasta=str(args.hasta), zona_accidentes='Europe/Madrid',
                  granularidad='distrito-día; no equivale al panel horario existente',
                  ausencia_accidentes='Sin registro se etiqueta como cero dentro del periodo declarado.',
                  union_temporal='Fecha civil del accidente = etiqueta fecha de AEMET, sin convertir ni desplazar el día. Unión retrospectiva; periodos meteorológicos no necesariamente civiles.',
                  precipitacion='AEMET prec es de 07 a 07. Ip y Acum quedan como indicadores, nunca como cero.',
                  agregacion='Media de valores numéricos de estaciones dentro del distrito; no se suman precipitaciones entre estaciones. Cada n_aemet_* indica su soporte.',
                  fuente='AEMET, autora de los datos. https://www.aemet.es/es/nota_legal',
                  estaciones_sha256=fingerprint(args.estaciones), diarios_sha256=fingerprint(args.diarios),
                  limites='No extrapola clima a distritos sin estación. Los valores diarios observados no son predictores anticipados de la misma hora o día.',
                  cortes_propuestos={'entrenamiento': list(range(2019, 2025)), 'validacion': 2025, 'reserva': 2026})
    return result


# ==============================================================================
# PASO 3: Exportar un CSV único y legible por tabla
# QUÉ: Escribir separador ;, UTF-8 y campos vacíos para los valores ausentes.
# POR QUÉ: El CSV permite inspección manual sin modificar las salidas actuales.
# ==============================================================================
def write_single_csv(frame, path):
    with TemporaryDirectory(prefix='.csv-', dir=path.parent.parent) as temporary:
        folder = Path(temporary) / 'partes'
        frame.coalesce(1).write.option('header', True).option('sep', ';').csv(str(folder))
        next(folder.glob('part-*.csv')).rename(path)


# ==============================================================================
# PASO 4: Publicar las tres tablas con recuentos verificados
# QUÉ: Guardar meteorología distrito-día, accidentes enriquecidos y panel diario.
# POR QUÉ: El expediente se usa internamente y no se exporta como predictor.
# ==============================================================================
def save_tables(accidents, weather, panel, report, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.aemet-dataset-', dir=output.parent) as tmp:
        staging = Path(tmp) / 'resultado'
        staging.mkdir()
        weather.write.parquet(str(staging / 'meteorologia_distrito_dia'))
        write_table_csv(weather, staging / 'meteorologia_distrito_dia.csv')
        panel.write.parquet(str(staging / 'panel_distrito_dia'))
        write_single_csv(accidents.drop('num_expediente'), staging / 'accidentes_aemet_diario.csv')
        write_single_csv(panel, staging / 'panel_distrito_dia.csv')
        saved = panel.sparkSession.read.parquet(str(staging / 'panel_distrito_dia'))
        if saved.count() != report['casillas']:
            raise ValueError('El Parquet guardado no conserva el recuento del panel.')
        save_json(staging / 'calidad.json', report)
        staging.rename(output)


# ==============================================================================
# PASO 5: Construir el nuevo dataset sin sobrescribir ninguno
# QUÉ: Unir por fecha y distrito, conciliar y mostrar solo agregados pequeños.
# POR QUÉ: La rama AEMET debe poder revisarse independientemente del pipeline horario.
# ==============================================================================
def run(spark, args):
    if args.output.exists():
        raise FileExistsError(f'La salida ya existe: {args.output}. Usa otro --output.')
    accidents, weather, districts = load_sources(spark, args)
    try:
        joined = join_accidents(accidents, weather).persist()
        try:
            panel, included = make_daily_panel(spark, accidents, weather, districts, args.desde, args.hasta)
            panel = panel.persist()
            try:
                report = summarize(panel, joined, included, args)
                panel.groupBy('anio').agg(F.count('*').alias('casillas'), F.sum('label').alias('positivas')).orderBy('anio').show(8)
                save_tables(joined, weather, panel, report, args.output)
                print(json.dumps(report, indent=2, ensure_ascii=False))
            finally:
                panel.unpersist()
        finally:
            joined.unpersist()
    finally:
        weather.unpersist()


# ==============================================================================
# PASO 6: Declarar el periodo de accidentes, no el de publicación meteorológica
# QUÉ: Usar 2019–agosto de 2026 según la cobertura local documentada.
# POR QUÉ: No se etiquetan como ceros los días futuros o sin cobertura de accidentes.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--estaciones', type=Path, default=ROOT / 'data/aemet/01-estaciones/estaciones_madrid.csv')
    parser.add_argument('--diarios', type=Path, default=ROOT / 'data/aemet/02-diarios/diarios_estacion.csv')
    parser.add_argument('--desde', type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument('--hasta', type=date.fromisoformat, default=date(2026, 8, 31))
    parser.add_argument('--output', type=Path, default=AEMET_DAILY)
    args = parser.parse_args()
    if not date(2019, 1, 1) <= args.desde <= args.hasta <= date(2026, 8, 31):
        parser.error('El periodo debe estar dentro de la cobertura local: 2019-01-01 a 2026-08-31.')
    for path in (args.estaciones, args.diarios):
        if not path.is_file():
            parser.error(f'Falta {path}. Ejecuta primero 01.2 y 01.3.')
    if args.output.exists():
        parser.error(f'La salida ya existe: {args.output}. Usa otro --output.')
    spark = (SparkSession.builder.master('local[2]').appName('DatasetAlternativoAemetDiario')
             .config('spark.sql.session.timeZone', 'Europe/Madrid')
             .config('spark.sql.legacy.timeParserPolicy', 'CORRECTED')
             .config('spark.sql.shuffle.partitions', '4').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    try:
        run(spark, args)
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
