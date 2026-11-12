"""Unit tests for daily count features (synthetic data)."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from count_features import FIRST_DAY, add_features, daily_counts, easter, holidays  # noqa: E402


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").appName("tests")
               .config("spark.sql.shuffle.partitions", "1").getOrCreate())
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def test_easter_and_holidays():
    assert easter(2024) == date(2024, 3, 31) and easter(2026) == date(2026, 4, 5)
    h = holidays(range(2024, 2025))
    assert date(2024, 3, 29) in h and date(2024, 3, 28) in h  # Good Friday, Holy Thursday
    assert date(2024, 5, 15) in h and date(2024, 11, 9) in h


def accidents(spark, days):
    """Accidents in district 1 on the given day offsets (repeats = several accidents)."""
    rows = [(1, FIRST_DAY + timedelta(days=d)) for d in days] + [(None, FIRST_DAY)]
    return spark.createDataFrame(rows, "cod_distrito int, fecha_accidente date")


def test_grid_fills_zeros(spark):
    grid = daily_counts(accidents(spark, [0, 0, 2]), spark, FIRST_DAY + timedelta(days=3))
    assert grid.count() == 21 * 4  # every district and day, accidents without district dropped
    d1 = {r.fecha: r.accidentes for r in grid.filter("cod_distrito = 1").collect()}
    assert [d1[FIRST_DAY + timedelta(days=i)] for i in range(4)] == [2, 0, 1, 0]


def test_features_use_only_past_days(spark):
    # One accident per day for 40 days, then 10 on day 40.
    days = list(range(40)) + [40] * 10
    feats = add_features(daily_counts(accidents(spark, days), spark, FIRST_DAY + timedelta(days=41)), spark)
    rows = {r.fecha: r for r in feats.filter("cod_distrito = 1").collect()}
    d40, d41 = rows[FIRST_DAY + timedelta(days=40)], rows[FIRST_DAY + timedelta(days=41)]
    assert d40.accidentes == 10
    assert (d40.lag_1, d40.media_7, d40.media_28, d40.media_mismo_dia_4s) == (1, 1.0, 1.0, 1.0)  # day 40 not used
    assert d41.lag_1 == 10 and d41.media_7 == pytest.approx(16 / 7)
    assert min(rows) == FIRST_DAY + timedelta(days=28)  # incomplete history dropped
