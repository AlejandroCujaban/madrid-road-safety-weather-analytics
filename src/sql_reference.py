"""Ejecuta las seis consultas SQL de referencia sobre la base municipal."""
from contextlib import closing
from math import isclose
from pathlib import Path

import duckdb

DATABASE = Path(__file__).resolve().parents[1] / "data/processed/madrid.duckdb"

# ==============================================================================
# PASO 1: Contar accidentes consolidados
# QUÉ: Consultar el total, los máximos y la evolución anual en accidentes.
# POR QUÉ: Una fila de esta tabla representa un accidente registrado.
# ==============================================================================
ACCIDENTES_2025 = """
SELECT count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01';
"""

DISTRITO_2025 = """
SELECT distrito, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01'
  AND cod_distrito IS NOT NULL AND nullif(trim(distrito), '') IS NOT NULL
GROUP BY cod_distrito, distrito
ORDER BY accidentes DESC, cod_distrito ASC, distrito ASC
LIMIT 1;
"""

HORA_2025 = """
SELECT hour(hora) AS hora_del_dia, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01'
  AND hora IS NOT NULL
GROUP BY 1
ORDER BY accidentes DESC, hora_del_dia ASC
LIMIT 1;
"""

EVOLUCION_ANUAL = """
SELECT year(fecha_accidente) AS anio, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2019-01-01'
  AND fecha_accidente < DATE '2026-01-01'
GROUP BY 1
ORDER BY anio;
"""

# ==============================================================================
# PASO 2: Medir cobertura y accidentalidad por precipitación
# QUÉ: Clasificar las distrito-horas del panel y calcular la proporción por grupo.
# POR QUÉ: Cada categoría tiene su propio denominador y NULL indica dato ausente.
# ==============================================================================
HORAS_PRECIPITACION = """
SELECT countif(precipitacion > 0) AS positivas,
       countif(precipitacion = 0) AS cero,
       countif(precipitacion IS NULL) AS ausentes,
       count(*) AS total_distrito_horas
FROM panel_distrito_hora
WHERE anio BETWEEN 2019 AND 2025;
"""

ACCIDENTES_PRECIPITACION = """
WITH horas AS (
    SELECT CASE
               WHEN precipitacion > 0 THEN 'positiva'
               WHEN precipitacion = 0 THEN 'cero'
               WHEN precipitacion IS NULL THEN 'ausente'
               ELSE 'invalida'
           END AS categoria,
           num_accidentes, label
    FROM panel_distrito_hora
    WHERE anio BETWEEN 2019 AND 2025
)
SELECT categoria, count(*) AS distrito_horas,
       sum(num_accidentes) AS accidentes,
       countif(label = 1) AS distrito_horas_con_accidentes,
       countif(label = 1)::DOUBLE / count(*) AS proporcion_con_accidentes
FROM horas
GROUP BY categoria
ORDER BY CASE categoria
             WHEN 'positiva' THEN 1 WHEN 'cero' THEN 2 WHEN 'ausente' THEN 3 ELSE 4
         END;
"""

CONSULTAS = {
    "SQL-01": ACCIDENTES_2025,
    "SQL-02": DISTRITO_2025,
    "SQL-03": HORA_2025,
    "SQL-04": EVOLUCION_ANUAL,
    "SQL-05": HORAS_PRECIPITACION,
    "SQL-06": ACCIDENTES_PRECIPITACION,
}

# ==============================================================================
# PASO 3: Conciliar las respuestas
# QUÉ: Comprobar el total de 2025 y los recuentos y proporciones por categoría.
# POR QUÉ: Una categoría omitida o un denominador incorrecto altera la comparación.
# ==============================================================================
def validar_resultados(resultados):
    total_2025 = resultados["SQL-01"][0][0]
    if dict(resultados["SQL-04"]).get(2025) != total_2025:
        raise ValueError("El total de 2025 difiere entre SQL-01 y SQL-04.")

    positivas, cero, ausentes, total = resultados["SQL-05"][0]
    esperados = {"positiva": positivas, "cero": cero, "ausente": ausentes}
    if sum(esperados.values()) != total:
        raise ValueError("Las categorías de precipitación no cubren todo el periodo.")

    grupos = resultados["SQL-06"]
    observados = {categoria: horas for categoria, horas, *_ in grupos}
    if observados != {categoria: horas for categoria, horas in esperados.items() if horas}:
        raise ValueError("Las categorías o sus recuentos difieren entre SQL-05 y SQL-06.")
    for categoria, horas, _, con_accidentes, proporcion in grupos:
        if not 0 <= con_accidentes <= horas or not isclose(proporcion, con_accidentes / horas):
            raise ValueError(f"Proporción incoherente para precipitación {categoria}.")


# ==============================================================================
# PASO 4: Ejecutar las consultas y mostrar sus columnas y filas
# QUÉ: Abrir DuckDB en solo lectura y cerrar la conexión incluso si falla una consulta.
# POR QUÉ: El catálogo ejecuta SQL fijo contra una base que también usan otros procesos.
# ==============================================================================
def main():
    resultados = {}
    with closing(duckdb.connect(str(DATABASE), read_only=True)) as db:
        for identificador, sql in CONSULTAS.items():
            cursor = db.execute(sql)
            columnas = [columna[0] for columna in cursor.description]
            filas = cursor.fetchall()
            resultados[identificador] = filas
            print(f"\n{identificador}")
            print("\t".join(columnas))
            for fila in filas:
                print("\t".join(map(str, fila)))
    validar_resultados(resultados)
    print("\nComprobaciones superadas.")


if __name__ == "__main__":
    main()
