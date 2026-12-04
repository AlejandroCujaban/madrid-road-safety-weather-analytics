"""Resumen diario reproducible para explorar el panel sin ejecutar Spark en Dash."""
import argparse
from pathlib import Path

import pandas as pd

from eda_ayuntamiento import PANEL, measurements, panel_fields, read_blocks
from project_paths import PROCESSED

SUMMARY = PROCESSED / "dashboard/resumen_diario.csv"
METRICS = ["franjas", "accidentes", "positivas", "medicion"]


# ==============================================================================
# PASO 1: Validar claves y agregar un bloque del panel
# QUÉ: Reutilizar calendario, etiquetas y cobertura del EDA existente.
# POR QUÉ: Las dos horas de otoño son instantes distintos antes de sumar por día.
# ==============================================================================
def daily_block(block, seen):
    facts, local_time = panel_fields(block, measurements(block))
    keys = pd.MultiIndex.from_arrays([block.distrito, local_time])
    if keys.has_duplicates or any(key in seen for key in keys):
        raise ValueError("El panel contiene claves distrito + instante duplicadas.")
    seen.update(keys)
    facts["fecha"] = local_time.dt.strftime("%Y-%m-%d")
    return facts.groupby(["fecha", "distrito"])[METRICS].sum().reset_index()


# ==============================================================================
# PASO 2: Guardar el agregado diario y comprobar sus totales
# QUÉ: Leer por bloques y retener solo las claves y los resúmenes pequeños.
# POR QUÉ: Dash necesita fechas y distritos combinables; el EDA HTML no los guarda.
# ==============================================================================
def prepare_summary(source=PANEL, output=SUMMARY):
    fields = ["fecha_hora", "distrito", "anio", "mes", "dia_semana",
              "hora_del_dia", "num_accidentes", "label"]
    _, blocks = read_blocks(Path(source), fields)
    parts, seen = [], set()
    for block in blocks:
        parts.append(daily_block(block, seen))
    if not parts:
        raise ValueError("El panel está vacío.")
    daily = pd.concat(parts).groupby(["fecha", "distrito"])[METRICS].sum().reset_index()
    print(daily.dtypes.to_string())
    print(daily.head(5).to_string(index=False))
    print("Totales:", daily[METRICS].sum().to_dict())
    print("Negativas:", int((daily.franjas - daily.positivas).sum()))
    print("Sin ninguna medición:", int((daily.franjas - daily.medicion).sum()))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    daily.to_csv(output, index=False)
    return daily


# ==============================================================================
# PASO 3: Consultar exclusivamente agregados preparados
# QUÉ: Filtrar fechas inclusivas y distritos; resumir según el calendario local.
# POR QUÉ: Un filtro vacío debe mostrar ausencia de datos sin inventar ceros.
# ==============================================================================
def select_daily(daily, start, end, districts):
    if not start or not end or start > end or not districts:
        return daily.iloc[:0].copy()
    mask = daily.fecha.between(str(start)[:10], str(end)[:10])
    return daily.loc[mask & daily.distrito.isin(districts)].copy()


def time_series(selected, frequency):
    periods = {"anual": "Y", "mensual": "M", "semanal": "W-SUN"}
    if frequency not in periods:
        raise ValueError("Agregación desconocida.")
    values = selected.copy()
    dates = pd.to_datetime(values.fecha)
    values["periodo"] = dates.dt.to_period(periods[frequency]).dt.start_time
    return values.groupby("periodo", as_index=False)[METRICS].sum()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", type=Path, default=PANEL)
    parser.add_argument("--salida", type=Path, default=SUMMARY)
    args = parser.parse_args()
    prepare_summary(args.entrada, args.salida)
