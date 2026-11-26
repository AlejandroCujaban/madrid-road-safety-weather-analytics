"""Construye años completos por distrito AEMET y reconstruye tres horas de lluvia."""
import argparse
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession, functions as F

from aemet_daily import assert_unique
from aemet_hourly import KEYS, ZONE, build_panel, calendar, prepare_daily
from aemet_http import save_json
from output_formats import write_table_csv
from project_paths import ROOT, AEMET as PROCESSED

OUTPUT = PROCESSED / '02.3-aemet_horario'


# ==============================================================================
# PASO 1: Revisar cobertura completa, claves y valores supuestos
# QUÉ: Contar horas por distrito y ceros de lluvia y medir ausencias de las fuentes.
# POR QUÉ: El informe permite auditar la reconstrucción sin añadir columnas al CSV.
# ==============================================================================
def quality(panel, daily, first_year, last_year):
    assert_unique(panel, KEYS, 'Panel horario AEMET')
    start = datetime(first_year, 1, 1, tzinfo=ZONE)
    end = datetime(last_year + 1, 1, 1, tzinfo=ZONE)
    expected = int((end.timestamp() - start.timestamp()) // 3600)
    rows = panel.groupBy('cod_distrito', 'distrito').agg(F.count('*').alias('horas')).collect()
    if any(r.horas != expected for r in rows):
        raise ValueError('Faltan horas en algún distrito AEMET.')
    missing = panel.agg(F.count_if(F.col('tmed').isNull()).alias('sin_tmed'),
                        F.count_if(F.col('pintMax') == 0).alias('lluvia_cero')).first().asDict()
    valid = F.trim('horaPIntMax').rlike(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    unresolved = daily.filter(~F.coalesce(valid, F.lit(False))).count()
    return dict(horas=sum(r.horas for r in rows), desde=start.date().isoformat(),
                hasta=f'{last_year}-12-31', por_distrito=[r.asDict() for r in rows],
                dias_sin_hora_lluvia_concreta=unresolved, **missing)


# ==============================================================================
# PASO 2: Publicar tablas y decisiones como una sola salida completa
# QUÉ: Releer el Parquet, comprobar sus filas y exportar CSV e informe de calidad.
# POR QUÉ: Un fallo de escritura debe impedir que aparezca una salida terminada.
# ==============================================================================
def publish(panel, report, output):
    report.update(zona='Europe/Madrid; horas AEMET interpretadas en UTC.',
                  lluvia='Reconstrucción retrospectiva de pintMax en mm/h. Tres franjas '
                         '50 % / 100 % / 50 %. Pico en la franja que contiene horaPIntMax. '
                         'En solapes se usa el máximo. Fuera de los episodios se asume cero, '
                         'también con hora ausente o Varias y en fechas sin observación.',
                  campos_diarios='prec conserva mm diarios de 07 a 07; sol conserva horas de '
                                 'insolación. Los demás campos diarios se repiten sin imputación.',
                  objetivo='Las etiquetas de accidentes se incorporan internamente al entrenar.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.aemet-horario-', dir=output.parent) as tmp:
        staging = Path(tmp) / 'resultado'
        panel.write.parquet(str(staging / 'panel_distrito_hora'))
        saved = panel.sparkSession.read.parquet(str(staging / 'panel_distrito_hora'))
        if saved.count() != report['horas']:
            raise ValueError('El panel publicado no conserva el número de horas.')
        write_table_csv(saved, staging / 'panel_distrito_hora.csv')
        save_json(staging / 'calidad.json', report)
        staging.rename(output)


# ==============================================================================
# PASO 3: Leer fuentes originales y generar los ocho años completos
# QUÉ: Construir el calendario independiente de la cobertura del panel municipal.
# POR QUÉ: Todas las horas de cada distrito deben existir aunque falten mediciones.
# ==============================================================================
def run(spark, args):
    if args.output.exists():
        raise FileExistsError(f'La salida ya existe: {args.output}')
    reader = spark.read.option('header', True).option('sep', ';')
    stations = reader.csv(str(args.estaciones))
    daily = prepare_daily(reader.csv(str(args.diarios)))
    daily = daily.filter(F.year('_fecha').between(args.desde_anio, args.hasta_anio))
    if daily.join(stations.select('indicativo'), 'indicativo', 'left_anti').limit(1).count():
        raise ValueError('Hay diarios de estaciones ajenas al catálogo AEMET.')
    hours = calendar(spark, stations, args.desde_anio, args.hasta_anio)
    panel = build_panel(hours, daily).persist()
    try:
        panel.select('fecha_hora', 'cod_distrito', 'pintMax').show(3, truncate=False)
        report = quality(panel, daily, args.desde_anio, args.hasta_anio)
        publish(panel, report, args.output)
        print(f"Guardado en {args.output}: {report['horas']} horas.", flush=True)
    finally:
        panel.unpersist()


# ==============================================================================
# PASO 4: Elegir años, fuentes y destino desde la raíz
# QUÉ: Usar 2019–2026 completos por defecto y validar las entradas locales.
# POR QUÉ: El calendario completo y la disponibilidad real se documentan por separado.
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diarios', type=Path, default=ROOT / 'data/aemet/02-diarios/diarios_estacion.csv')
    parser.add_argument('--estaciones', type=Path, default=ROOT / 'data/aemet/01-estaciones/estaciones_madrid.csv')
    parser.add_argument('--desde-anio', type=int, default=2019)
    parser.add_argument('--hasta-anio', type=int, default=2026)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    if not 1 <= args.desde_anio <= args.hasta_anio <= 9998:
        parser.error('El intervalo de años no es válido.')
    if args.output.exists() or not all(p.is_file() for p in [args.diarios, args.estaciones]):
        parser.error('La salida ya existe o faltan los CSV de las fuentes originales.')
    spark = (SparkSession.builder.master('local[2]').appName('PanelHorarioAemet')
             .config('spark.sql.session.timeZone', ZONE.key)
             .config('spark.sql.shuffle.partitions', '4').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    try:
        run(spark, args)
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
