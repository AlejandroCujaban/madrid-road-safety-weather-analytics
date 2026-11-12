"""Daily accident counts per district and forecasting features.

Every feature for day t uses only calendar information or counts up to t-1,
so the same features can be computed on a stream.
"""
from datetime import date, timedelta

from pyspark.sql import DataFrame, SparkSession, Window, functions as F

DISTRICTS = list(range(1, 22))
FIRST_DAY = date(2019, 1, 1)

# Approximate holidays in Madrid city: national fixed days, Holy Thursday and Good
# Friday, 2 May (Community of Madrid), 15 May and 9 November (city). Moves to Monday
# and year-specific regional changes are not modelled.
FIXED_HOLIDAYS = [(1, 1), (1, 6), (5, 1), (5, 2), (5, 15), (8, 15), (10, 12), (11, 1),
                  (11, 9), (12, 6), (12, 8), (12, 25)]

LAG_FEATURES = ["lag_1", "lag_7", "media_7", "media_28", "media_mismo_dia_4s", "ciudad_media_7"]
CALENDAR_FEATURES = ["dia_semana", "mes", "festivo", "vispera_festivo", "anios_desde_2019"]


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def holidays(years: range) -> list[date]:
    days = []
    for y in years:
        days += [date(y, m, d) for m, d in FIXED_HOLIDAYS]
        e = easter(y)
        days += [e - timedelta(days=3), e - timedelta(days=2)]
    return sorted(days)


def daily_counts(accidents: DataFrame, spark: SparkSession, last_day: date) -> DataFrame:
    """Complete district x day grid; days without accidents get 0."""
    days = spark.sql(f"SELECT explode(sequence(DATE'{FIRST_DAY}', DATE'{last_day}')) AS fecha")
    districts = spark.createDataFrame([(d,) for d in DISTRICTS], "cod_distrito int")
    counts = (accidents.filter(F.col("cod_distrito").isNotNull())
              .groupBy("cod_distrito", F.col("fecha_accidente").alias("fecha"))
              .agg(F.count(F.lit(1)).alias("accidentes")))
    return (districts.crossJoin(days).join(counts, ["cod_distrito", "fecha"], "left")
            .fillna(0, ["accidentes"]))


def add_features(grid: DataFrame, spark: SparkSession) -> DataFrame:
    years = range(FIRST_DAY.year, 2031)
    hol = spark.createDataFrame([(d,) for d in holidays(years)], "fecha date").withColumn("festivo", F.lit(1))
    eve = hol.select(F.date_sub("fecha", 1).alias("fecha")).withColumn("vispera_festivo", F.lit(1))
    w = Window.partitionBy("cod_distrito").orderBy("fecha")
    past = lambda n: w.rowsBetween(-n, -1)  # the grid is complete, so rows are days
    city = (grid.groupBy("fecha").agg(F.sum("accidentes").alias("_ciudad"))
            .withColumn("ciudad_media_7", F.avg("_ciudad").over(Window.orderBy("fecha").rowsBetween(-7, -1)) / len(DISTRICTS))
            .drop("_ciudad"))
    df = (grid.join(F.broadcast(hol), "fecha", "left").join(F.broadcast(eve.dropDuplicates()), "fecha", "left")
          .fillna(0, ["festivo", "vispera_festivo"])
          .join(city, "fecha")
          .withColumn("dia_semana", (F.dayofweek("fecha") + 5) % 7 + 1)
          .withColumn("mes", F.month("fecha"))
          .withColumn("anios_desde_2019", F.datediff("fecha", F.lit(FIRST_DAY)) / 365.25)
          .withColumn("lag_1", F.lag("accidentes", 1).over(w))
          .withColumn("lag_7", F.lag("accidentes", 7).over(w))
          .withColumn("media_7", F.avg("accidentes").over(past(7)))
          .withColumn("media_28", F.avg("accidentes").over(past(28)))
          .withColumn("media_mismo_dia_4s", (F.lag("accidentes", 7).over(w) + F.lag("accidentes", 14).over(w)
                                             + F.lag("accidentes", 21).over(w) + F.lag("accidentes", 28).over(w)) / 4))
    # The first 28 days have incomplete history.
    return df.filter(F.col("fecha") >= F.date_add(F.lit(FIRST_DAY), 28))
