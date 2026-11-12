"""Unit tests for accident cleaning with small synthetic records (no real data)."""
import sys
from datetime import date, datetime
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from accident_cleaning import (SOURCE_COLUMNS, clean_people, malformed_numbers,  # noqa: E402
                               summarize_accidents, unmapped_values)

BASE = {
    "num_expediente": "E1", "fecha": "04/02/2019", "hora": "9:10:00", "localizacion": "CALLE X",
    "numero": "1", "cod_distrito": "1", "distrito": "CENTRO", "tipo_accidente": "Alcance",
    "estado_meteorológico": "Despejado", "tipo_vehiculo": "Turismo", "tipo_persona": "Conductor",
    "rango_edad": "De 30 a 34 años", "sexo": "Mujer", "cod_lesividad": "14",
    "lesividad": "Sin asistencia sanitaria", "coordenada_x_utm": "440068",
    "coordenada_y_utm": "4475679", "positiva_alcohol": "N", "positiva_droga": "NULL",
}


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").appName("tests")
               .config("spark.sql.shuffle.partitions", "1").getOrCreate())
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def frame(spark, *rows, bom=False):
    records = [{**BASE, **r} for r in rows]
    columns = [("﻿" + c if bom and i == 0 else c) for i, c in enumerate(SOURCE_COLUMNS)]
    return spark.createDataFrame([[r[c] for c in SOURCE_COLUMNS] for r in records], columns)


def test_missing_markers_and_bom(spark):
    people = clean_people(frame(spark, {"estado_meteorológico": "NULL"}, {"estado_meteorológico": " "}, bom=True)).collect()
    assert [p["estado_meteorológico"] for p in people] == [None, None]
    assert people[0]["num_expediente"] == "E1"


def test_types_and_time_features(spark):
    p = clean_people(frame(spark, {})).first()
    assert p["fecha_accidente"] == date(2019, 2, 4)
    assert p["fecha_hora"] == datetime(2019, 2, 4, 9, 10)
    assert (p["hora_del_dia"], p["dia_semana"], p["fin_de_semana"]) == (9, 1, False)  # Monday


def test_dst_gap_time_is_kept(spark):
    # 2:30 on 31/03/2019 does not exist in Madrid local time; it must not shift.
    p = clean_people(frame(spark, {"fecha": "31/03/2019", "hora": "2:30:00"})).first()
    assert p["fecha_hora"] == datetime(2019, 3, 31, 2, 30)


def test_coordinates(spark):
    rows = clean_people(frame(spark, {"coordenada_x_utm": "442386,41", "coordenada_y_utm": "4475140,23"},
                              {"coordenada_x_utm": "0", "coordenada_y_utm": "0"},
                              {"coordenada_x_utm": "440000", "coordenada_y_utm": "NULL"})).collect()
    assert (rows[0]["coordenada_x_utm"], rows[0]["coordenada_y_utm"]) == (442386.41, 4475140.23)
    assert (rows[1]["coordenada_x_utm"], rows[1]["coordenada_y_utm"]) == (None, None)
    assert rows[2]["coordenada_x_utm"] is None  # a half point is not kept


def test_malformed_numbers_become_null_and_are_counted(spark):
    raw = frame(spark, {"coordenada_x_utm": "#¡VALOR!", "coordenada_y_utm": "#¡VALOR!"})
    p = clean_people(raw).first()
    assert (p["coordenada_x_utm"], p["coordenada_y_utm"]) == (None, None)
    assert malformed_numbers(raw) == {"cod_distrito": 0, "cod_lesividad": 0,
                                      "coordenada_x_utm": 1, "coordenada_y_utm": 1}


def test_groups(spark):
    p = clean_people(frame(spark, {"estado_meteorológico": "LLuvia intensa", "tipo_vehiculo": "VMU eléctrico",
                                   "tipo_persona": "Peatón (atropello sc)", "rango_edad": "Más de 74 años"})).first()
    assert (p["meteo_grupo"], p["vehiculo_grupo"], p["persona_grupo"], p["edad_grupo"]) == \
        ("lluvia", "bici_vmp", "peaton", "75_mas")


def test_severity_scale(spark):
    codes = ["14", "7", "2", "3", "4", "77", "NULL", ""]
    people = clean_people(frame(spark, *[{"cod_lesividad": c} for c in codes])).collect()
    assert [p["gravedad"] for p in people] == ["ileso", "leve", "leve", "grave", "fallecido", None, None, None]


def test_alcohol_and_drugs(spark):
    people = clean_people(frame(spark, {"positiva_alcohol": "S", "positiva_droga": "1"},
                                {"positiva_alcohol": "N", "positiva_droga": ""},
                                {"positiva_alcohol": "NULL"})).collect()
    assert [p["alcohol_positivo"] for p in people] == [True, False, None]
    assert [p["droga_positivo"] for p in people] == [True, None, None]  # null is not negative


def test_unmapped_values_are_reported(spark):
    people = clean_people(frame(spark, {"tipo_vehiculo": "Nave espacial"}, {"cod_lesividad": "77"}))
    assert unmapped_values(people) == {"tipo_vehiculo": ["Nave espacial"]}


def test_accident_summary(spark):
    rows = frame(spark,
                 {"tipo_vehiculo": "Turismo", "cod_lesividad": "7", "positiva_alcohol": "S"},
                 {"tipo_vehiculo": "Motocicleta > 125cc", "cod_lesividad": "3"},
                 {"tipo_persona": "Pasajero", "tipo_vehiculo": "Turismo", "cod_lesividad": "NULL"},
                 {"tipo_persona": "Peatón", "tipo_vehiculo": "Turismo", "cod_lesividad": "1"},
                 {"num_expediente": "E2", "cod_lesividad": "NULL", "positiva_alcohol": "NULL"})
    acc = {r["num_expediente"]: r for r in summarize_accidents(clean_people(rows)).collect()}
    e1, e2 = acc["E1"], acc["E2"]
    assert (e1["n_implicados"], e1["n_conductores"], e1["n_pasajeros"], e1["n_peatones"]) == (4, 2, 1, 1)
    # Pedestrian and passenger rows are not counted as vehicles.
    assert (e1["n_vehiculos"], e1["n_vehiculos_turismo"], e1["n_vehiculos_motocicleta"]) == (2, 1, 1)
    assert (e1["hay_peaton"], e1["hay_moto_ciclomotor"], e1["hay_bici_vmp"]) == (True, True, False)
    assert (e1["gravedad_max"], e1["n_gravedad_conocida"], e1["grave_o_fallecido"]) == ("grave", 3, True)
    assert (e1["alcohol_positivo"], e1["droga_positivo"]) == (True, None)
    assert (e2["gravedad_max"], e2["grave_o_fallecido"], e2["alcohol_positivo"]) == (None, None, None)
    assert e1["fecha_hora"] == datetime(2019, 2, 4, 9, 10) and not e1["conflicto_hora"]


def test_conflicting_accident_field_is_null(spark):
    rows = frame(spark, {"tipo_accidente": "Alcance"}, {"tipo_accidente": "Caída"})
    acc = summarize_accidents(clean_people(rows)).first()
    assert acc["tipo_accidente"] is None and acc["conflicto_tipo_accidente"]
