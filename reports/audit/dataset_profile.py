"""Read-only audit, run from repository root. Write aggregate JSON to stdout."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("data")
ZONE = "Europe/Madrid"
CONFIG = json.loads(Path("config/districts.json").read_text())
DISTRICTS = {int(k): v for k, v in CONFIG["distritos"].items()}
STATIONS = {int(k): v for k, v in CONFIG["estaciones"].items()}
NAMES = dict(zip([81, 82, 83, 86, 87, 88, 89], [
    "velocidad_viento", "direccion_viento", "temperatura", "humedad_relativa",
    "presion_barometrica", "radiacion_solar", "precipitacion",
]))
LIMITS = dict(zip(NAMES.values(), [(0, 60), (0, 360), (-25, 50), (0, 100),
                                 (850, 1100), (0, 1400), (0, 100)]))


def read(path):
    return pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str,
                       keep_default_na=False).replace(r"^\s*$", None, regex=True)


def metadata(path, frame, date=None):
    result = dict(path=str(path), bytes=path.stat().st_size,
                  sha256=hashlib.sha256(path.read_bytes()).hexdigest(), rows=len(frame),
                  columns=len(frame.columns))
    if date is not None:
        result.update(start=str(date.min()), end=str(date.max()))
    return result


def counts(series):
    return {str(k): int(v) for k, v in series.value_counts(dropna=False).items()}


def valid_hour(series):
    return series.str.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d:[0-5]\d", na=False)


def ranges(series, name):
    number = pd.to_numeric(series, errors="coerce")
    good = number[np.isfinite(number)]
    lo, hi = LIMITS[name]
    return dict(min=float(good.min()), max=float(good.max()),
                p99=float(good.quantile(.99)), negative=int((good < 0).sum()),
                below=int((good < lo).sum()),
                above=int((good >= hi if name == "direccion_viento" else good > hi).sum()),
                invalid=int((series.notna() & ~np.isfinite(number)).sum()))


def processed():
    path = ROOT / "processed/01-accidentes_meteorologia_ordenado.csv"
    df = read(path)
    date = pd.to_datetime(df.fecha_accidente, format="%Y-%m-%d", errors="coerce")
    numeric = df[list(NAMES.values())]
    any_weather = numeric.notna().any(axis=1)
    return dict(file=metadata(path, df, date), null=df.isna().sum().to_dict(),
                distinct=df.nunique().to_dict(), years=counts(date.dt.year),
                districts=counts(df.cod_distrito), district_names=counts(df.distrito),
                duplicates_extra=int(df.duplicated().sum()),
                duplicates_all=int(df.duplicated(keep=False).sum()),
                invalid_date=int((date.isna() & df.fecha_accidente.notna()).sum()),
                invalid_time=int((~valid_hour(df.hora) & df.hora.notna()).sum()),
                unknown_code=int((df.cod_distrito.notna() &
                                  ~df.cod_distrito.isin(map(str, DISTRICTS))).sum()),
                code_name_different=int((df.distrito.notna() & (df.distrito !=
                    df.cod_distrito.map({str(k): v.upper() for k, v in DISTRICTS.items()}))).sum()),
                weather_any=int(any_weather.sum()), weather_all=int(numeric.notna().all(axis=1).sum()),
                ranges={name: ranges(df[name], name) for name in numeric},
                by_district=pd.DataFrame({"district": df.cod_distrito.fillna("missing"),
                                          "any": any_weather}).groupby("district")["any"].agg(
                                              ["size", "sum"]).to_dict("index"))


def accidents():
    items, files = [], []
    for path in sorted((ROOT / "accidentes").glob("*.csv")):
        df = read(path)
        date = pd.to_datetime(df.fecha, format="%d/%m/%Y", errors="coerce")
        year = int(path.stem[-4:])
        files.append(dict(**metadata(path, df, date),
                          duplicate_extra=int(df.duplicated().sum()),
                          missing_id=int(df.num_expediente.isna().sum()),
                          missing_date=int(df.fecha.isna().sum()),
                          invalid_date=int((date.isna() & df.fecha.notna()).sum()),
                          missing_time=int(df.hora.isna().sum()),
                          invalid_time=int((~valid_hour(df.hora) & df.hora.notna()).sum()),
                          outside_year=int((date.notna() & date.dt.year.ne(year)).sum()),
                          missing_code=int(df.cod_distrito.isna().sum()),
                          missing_name=int(df.distrito.isna().sum()),
                          missing_days=len(pd.date_range(date.min(), date.max()).difference(date)),
                          cases=df.num_expediente.nunique()))
        items.append(df.assign(file_year=year))
    df = pd.concat(items, ignore_index=True)
    id_year_mismatch = df.num_expediente.str.strip().str[:4].ne(df.fecha.str[-4:])
    time_parts = df.hora.str.split(":")
    fields = ["fecha", "hora", "cod_distrito", "distrito", "tipo_accidente",
              "estado_meteorológico", "coordenada_x_utm", "coordenada_y_utm"]
    clean = df[["num_expediente"] + fields].apply(lambda col: col.str.strip()).replace(
        {"": None, "NULL": None})
    grouped = clean.groupby("num_expediente")
    cardinality = grouped[fields].nunique()
    cases = grouped[fields].first().mask(cardinality.ne(1))
    date = pd.to_datetime(cases.fecha, format="%d/%m/%Y", errors="coerce")
    hour = pd.to_numeric(cases.hora.str.split(":").str[0], errors="coerce")
    local = date + pd.to_timedelta(hour.where(valid_hour(cases.hora)), unit="h")
    rel = local.dt.tz_localize(ZONE, ambiguous="NaT", nonexistent="NaT")
    utc_a = local.dt.tz_localize(ZONE, ambiguous=True, nonexistent="NaT")
    dst = local.notna() & rel.isna()
    code = pd.to_numeric(cases.cod_distrito, errors="coerce")
    eligible = rel.notna() & code.isin(DISTRICTS)
    occupied = pd.DataFrame({"district": code[eligible], "instant": rel[eligible].dt.tz_convert("UTC")})
    occupied["year"] = date[eligible].dt.year
    by_year = occupied.groupby("year").agg(cases=("district", "size"))
    by_year["positive_hours"] = occupied.drop_duplicates(["district", "instant"]).groupby("year").size()
    sizes = grouped.size()
    return dict(files=files, rows=len(df), unique_cases=len(cases),
                repeated_cases=int(sizes.gt(1).sum()), extra_rows=int((sizes - 1).sum()),
                id_year_mismatch_rows=int(id_year_mismatch.sum()),
                id_year_mismatch_cases=df.loc[id_year_mismatch, "num_expediente"].nunique(),
                nonzero_minutes=int(time_parts.str[1].ne("00").sum()),
                nonzero_seconds=int(time_parts.str[2].ne("00").sum()),
                cross_file_cases=int(df.groupby("num_expediente").file_year.nunique().gt(1).sum()),
                conflicts=cardinality.gt(1).sum().to_dict(),
                case_null=cases.isna().sum().to_dict(), case_years=counts(date.dt.year),
                case_unknown_nonnull=int((cases.cod_distrito.notna() & ~code.isin(DISTRICTS)).sum()),
                dst_ambiguous=int((dst & utc_a.notna()).sum()),
                dst_nonexistent=int((dst & utc_a.isna()).sum()),
                eligible=int(eligible.sum()), prototype_counts=by_year.to_dict("index")), occupied


def weather(occupied):
    paths = sorted((ROOT / "meteorologia").glob("*.csv"))
    files, chunks = [], []
    for path in paths:
        df = read(path)
        date = pd.to_datetime(df[["ANO", "MES", "DIA"]].rename(
            columns={"ANO": "year", "MES": "month", "DIA": "day"}), errors="coerce")
        files.append(dict(**metadata(path, df, date), invalid_dates=int(date.isna().sum()),
                          daily_duplicate_extra=int(df.duplicated().sum())))
        chunks.append(df.assign(date=date))
    df = pd.concat(chunks, ignore_index=True)
    cols = ["date", "ESTACION", "MAGNITUD"]
    df[["ESTACION", "MAGNITUD"]] = df[["ESTACION", "MAGNITUD"]].astype(int)
    coverage, raw, long = [], {}, []
    month_set = set(df.date.dt.to_period("M").dropna())
    expected = pd.period_range(df.date.min(), df.date.max(), freq="M")
    missing = sorted(str(p) for p in set(expected) - month_set)
    for code, group in df.groupby("MAGNITUD"):
        hour_names = [f"H{i:02}" for i in range(1, 25)]
        flag_names = [f"V{i:02}" for i in range(1, 25)]
        vals = group[hour_names].to_numpy().ravel()
        flags = group[flag_names].to_numpy().ravel()
        nums = pd.to_numeric(vals, errors="coerce")
        accepted = (flags == "V") & np.isfinite(nums) & group.date.notna().repeat(24).to_numpy()
        raw[str(code)] = dict(slots=len(vals), empty=int(pd.isna(vals).sum()),
                              flags=counts(pd.Series(flags)), accepted=int(accepted.sum()),
                              **(ranges(pd.Series(nums[accepted]), NAMES[code]) if code in NAMES else {}))
        daily = group[cols].loc[group.index.repeat(24)].reset_index(drop=True)
        daily["h"] = np.tile(np.arange(1, 25), len(group))
        daily["value"] = nums
        long.append(daily.loc[accepted])
    values = pd.concat(long, ignore_index=True)
    # Mirror Spark's elapsed-hour convention from local midnight for the audit.
    values["instant"] = (values.date.dt.tz_localize(ZONE).dt.tz_convert("UTC")
                         + pd.to_timedelta(values.h, unit="h"))
    keys = ["ESTACION", "MAGNITUD", "instant"]
    hourly = values.groupby(keys).value.agg(["size", "min", "max"]).reset_index()
    no_conflict = hourly[hourly["min"] == hourly["max"]].copy()
    no_conflict["district"] = no_conflict.ESTACION.map(STATIONS)
    no_conflict["month"] = no_conflict.instant.dt.tz_convert(ZONE).dt.strftime("%Y-%m")
    for (st, mag), g in no_conflict.groupby(["ESTACION", "MAGNITUD"]):
        coverage.append(dict(station=int(st), district=STATIONS.get(st), magnitude=int(mag),
                             valid_hours=len(g), start=str(g.instant.min()), end=str(g.instant.max()),
                             by_month=counts(g.month)))
    mapped = no_conflict[no_conflict.district.notna() & no_conflict.MAGNITUD.isin(NAMES)].copy()
    # Count hours with a variable after also applying the circular mean rule.
    angle = np.deg2rad(mapped["min"])
    mapped["sin"], mapped["cos"] = np.sin(angle), np.cos(angle)
    grouped = mapped.groupby(["district", "instant", "MAGNITUD"])[["sin", "cos"]].mean()
    grouped = grouped[(grouped.index.get_level_values("MAGNITUD") != 82) |
                      (grouped.abs().sum(axis=1) > 1e-12)].reset_index()
    grid = grouped.groupby(["district", "instant"]).MAGNITUD.nunique().rename("variables")
    eligible_weather = occupied.merge(grid, how="left", on=["district", "instant"],
                                      validate="many_to_one")
    weather_year = grouped.assign(year=grouped.instant.dt.tz_convert(ZONE).dt.year).groupby(
        ["year", "MAGNITUD"]).size()
    start = pd.Timestamp("2019-01-01", tz=ZONE).tz_convert("UTC")
    end = pd.Timestamp("2026-09-01", tz=ZONE).tz_convert("UTC")
    all_hours = grid[(grid.index.get_level_values("instant") >= start) &
                     (grid.index.get_level_values("instant") < end)]
    return dict(files=files, rows=len(df), bytes=sum(f["bytes"] for f in files),
                start=str(df.date.min()), end=str(df.date.max()), missing_months=missing,
                station_codes=sorted(set(df.ESTACION)), magnitude_codes=sorted(set(df.MAGNITUD)),
                province_municipality_count=len(df[["PROVINCIA", "MUNICIPIO"]].astype(int).drop_duplicates()),
                raw_by_magnitude=raw, station_hour_valid=len(hourly),
                station_hour_conflicts=int((hourly["min"] != hourly["max"]).sum()),
                extra_valid_slots=int((hourly["size"] - 1).sum()),
                station_coverage=coverage, district_hour_any=len(all_hours),
                district_hour_all=int(all_hours.eq(7).sum()),
                grid_2026_any=int((grid.index.get_level_values("instant").tz_convert(ZONE).year == 2026).sum()),
                eligible_with_weather=int(eligible_weather.variables.notna().sum()),
                by_year_magnitude={f"{a}-{b}": int(v) for (a, b), v in weather_year.items()},
                district_hours_period=counts(pd.Series(all_hours.index.get_level_values("district"))))


if __name__ == "__main__":
    accident_stats, occupied_slots = accidents()
    station_path = ROOT / "estaciones/estaciones-metereologicas.csv"
    stations = read(station_path)
    result = dict(processed=processed(), accidents=accident_stats,
                  stations=dict(**metadata(station_path, stations),
                                codes=counts(stations["CÓDIGO_CORTO"])),
                  weather=weather(occupied_slots))
    print(json.dumps(result, ensure_ascii=False, indent=2,
                     default=lambda value: value.item(), allow_nan=False))
