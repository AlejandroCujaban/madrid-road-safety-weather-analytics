# Consultas SQL de referencia para Madrid

Las seis consultas se verificaron sobre `data/processed/madrid.duckdb`. Las fechas de `accidentes` y el año de calendario `anio` del panel corresponden a Madrid. La copia de 2026 es parcial. Las comparaciones plurianuales cubren de 2019 a 2025, ambos inclusive.

## Reglas de negocio

- **Accidente.** Una fila de `accidentes` que representa un accidente consolidado.
- **Distrito-hora.** Una observación del panel para un distrito durante una hora física. Una misma hora aporta una observación por distrito.
- **Hora con accidentes.** Una distrito-hora con `label = 1`.
- **Hora sin accidentes.** Una distrito-hora con `label = 0`, que representa cero accidentes registrados.
- **Precipitación positiva.** Medición disponible mayor que cero.
- **Sin precipitación.** Medición disponible igual a cero.
- **Precipitación desconocida.** Valor `NULL`.
- **Proporción de horas con accidentes.** Distrito-horas con `label = 1` divididas entre todas las distrito-horas de su categoría. El resultado se expresa entre 0 y 1 en SQL.

Las comparaciones de precipitación son descriptivas y retrospectivas. El panel incluye accidentes asignables a una distrito-hora. Las categorías positiva, cero y ausente se basan en observaciones meteorológicas agregadas de cada distrito-hora. Un valor negativo indicaría un problema de calidad y haría fallar la conciliación del ejecutor.

## SQL-01 — Accidentes en 2025

**Pregunta.** ¿Cuántos accidentes hubo en Madrid durante 2025?

**Tabla.** `accidentes`

**Indicador.** Total de accidentes consolidados con fecha en 2025, incluidos los que carecen de distrito.

```sql
SELECT count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01';
```

**Columnas.** `accidentes` (entero).

**Interpretación.** Madrid registró **21.688 accidentes** durante 2025.

**Variaciones**

- ¿Cuál fue el total de accidentes en 2025?
- ¿Cuántos accidentes se registraron durante el año 2025?

## SQL-02 — Distrito con más accidentes

**Pregunta.** ¿Qué distrito de Madrid registró más accidentes durante 2025?

**Tabla.** `accidentes`

**Indicador.** Máximo recuento en 2025 agrupado por código y nombre. Se excluyen accidentes con distrito sin identificar. En caso de empate, se elige el menor código y después el primer nombre en orden ascendente.

```sql
SELECT distrito, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01'
  AND cod_distrito IS NOT NULL AND nullif(trim(distrito), '') IS NOT NULL
GROUP BY cod_distrito, distrito
ORDER BY accidentes DESC, cod_distrito ASC, distrito ASC
LIMIT 1;
```

**Columnas.** `distrito` (texto), `accidentes` (entero).

**Interpretación.** **Carabanchel**, con **1.536 accidentes** registrados.

**Variaciones**

- ¿Qué distrito encabezó el recuento de accidentes en 2025?
- ¿En qué distrito hubo más accidentes registrados en 2025?

## SQL-03 — Hora de mayor accidentalidad

**Pregunta.** ¿En qué hora del día se registraron más accidentes durante 2025?

**Tabla.** `accidentes`

**Indicador.** `hora` es un `TIME` local. `hour(hora)` toma la hora entera de 0 a 23, agrupando todos los minutos y segundos de esa franja. Se excluyen horas nulas. Las ocurrencias de una hora repetida de otoño comparten franja local. En caso de empate, se elige la hora más temprana.

```sql
SELECT hour(hora) AS hora_del_dia, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2025-01-01'
  AND fecha_accidente < DATE '2026-01-01'
  AND hora IS NOT NULL
GROUP BY 1
ORDER BY accidentes DESC, hora_del_dia ASC
LIMIT 1;
```

**Columnas.** `hora_del_dia` (entero), `accidentes` (entero).

**Interpretación.** La franja de **14:00 a 14:59** fue la de mayor recuento, con **1.442 accidentes**.

**Variaciones**

- ¿Cuál fue la franja de una hora con más accidentes en 2025?
- ¿A qué hora del reloj local se concentraron más accidentes en 2025?

## SQL-04 — Evolución anual

**Pregunta.** ¿Cómo evolucionó la cantidad de accidentes registrados en Madrid entre 2019 y 2025?

**Tabla.** `accidentes`

**Indicador.** Recuento por año civil completo disponible, en orden cronológico.

```sql
SELECT year(fecha_accidente) AS anio, count(*) AS accidentes
FROM accidentes
WHERE fecha_accidente >= DATE '2019-01-01'
  AND fecha_accidente < DATE '2026-01-01'
GROUP BY 1
ORDER BY anio;
```

**Columnas.** `anio` (entero), `accidentes` (entero).

**Interpretación.** De 2019 a 2025 se registraron **21.934, 14.172, 17.952, 20.212, 20.672, 20.698 y 21.688** accidentes, respectivamente. El mínimo del periodo se observa en 2020.

**Variaciones**

- ¿Cuántos accidentes hubo cada año de 2019 a 2025?
- ¿Cómo cambió el recuento anual de accidentes hasta 2025, partiendo de 2019?

## SQL-05 — Horas con precipitación

**Pregunta.** ¿Cuántas observaciones distrito-hora tuvieron precipitación positiva entre 2019 y 2025?

**Tabla.** `panel_distrito_hora`

**Indicador.** Número de distrito-horas con medición mayor que cero, junto con los recuentos de cero y ausencia para comprobar la cobertura.

```sql
SELECT countif(precipitacion > 0) AS positivas,
       countif(precipitacion = 0) AS cero,
       countif(precipitacion IS NULL) AS ausentes,
       count(*) AS total_distrito_horas
FROM panel_distrito_hora
WHERE anio BETWEEN 2019 AND 2025;
```

**Columnas.** `positivas`, `cero`, `ausentes`, `total_distrito_horas` (enteros).

**Interpretación.** Hubo **22.528** distrito-horas con precipitación positiva, **428.195** con cero y **838.005** sin medición, sobre **1.288.728** distrito-horas.

**Variaciones**

- ¿En cuántas casillas de distrito y hora se midió precipitación entre 2019 y 2025?
- ¿Cuántas distrito-horas tuvieron lluvia medida por encima de cero durante ese periodo?

## SQL-06 — Accidentes y precipitación

**Pregunta.** ¿Se registraron más accidentes durante las horas con precipitación positiva o durante las horas con precipitación cero entre 2019 y 2025?

**Tabla.** `panel_distrito_hora`

**Indicador.** Por categoría, suma de accidentes y proporción de distrito-horas con al menos un accidente. Una distrito-hora positiva puede contener varios accidentes. El denominador de cada proporción es el número de distrito-horas de su categoría.

```sql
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
```

**Columnas.** `categoria` (texto), `distrito_horas`, `accidentes`, `distrito_horas_con_accidentes` (enteros) y `proporcion_con_accidentes` (decimal entre 0 y 1).

**Interpretación.** Se registraron más accidentes en las distrito-horas con precipitación cero. La proporción observada de distrito-horas con accidentes fue mayor en la categoría de precipitación positiva. Son frecuencias históricas y no permiten atribuir causalidad a la precipitación.

| Medición | Distrito-horas | Accidentes | Distrito-horas con accidentes | Proporción |
|---|---:|---:|---:|---:|
| Positiva | 22.528 | 2.785 | 2.483 | 11,02 % |
| Cero | 428.195 | 38.103 | 35.381 | 8,26 % |
| Ausente | 838.005 | 96.436 | 88.006 | 10,50 % |

**Variaciones**

- ¿Cómo cambian los totales y las proporciones de accidentes por categoría de precipitación de 2019 a 2025?
- ¿Qué proporción de distrito-horas registró al menos un accidente con lluvia, sin lluvia y sin medición?
