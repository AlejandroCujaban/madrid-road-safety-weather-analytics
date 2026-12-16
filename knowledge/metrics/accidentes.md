# Indicadores de accidentes registrados

Usa `accidentes` para contar accidentes consolidados, incluidos los que carecen de distrito. Usa `panel_distrito_hora` para medir ocupación de casillas y cruzar accidentes asignables con precipitación. En el panel, `sum(num_accidentes)` cuenta accidentes y `countif(label = 1)` cuenta casillas con al menos uno.

## Recuentos desde accidentes

| Indicador | Fórmula en `accidentes` |
|---|---|
| Total registrado | `count(*)` |
| Total por distrito | `count(*)` con `GROUP BY cod_distrito, distrito` |
| Total por año civil | `count(*)` con `GROUP BY year(fecha_accidente)` |

Para series de años completos, filtra con `fecha_accidente >= DATE '2019-01-01' AND fecha_accidente < DATE '2026-01-01'`. En un desglose que deba sumar el total, conserva el grupo de distrito desconocido. Para un ranking de distritos identificados aplica el criterio de [SQL-02](../sql_examples.md#sql-02--distrito-con-más-accidentes).

## Recuentos y proporción desde el panel

```sql
SELECT count(*) AS distrito_horas,
       sum(num_accidentes) AS accidentes_asignados,
       countif(label = 1) AS distrito_horas_con_accidentes,
       countif(label = 1)::DOUBLE / nullif(count(*), 0) AS proporcion
FROM panel_distrito_hora
WHERE anio BETWEEN 2019 AND 2025;
```

El denominador incluye todas las casillas del grupo y periodo seleccionados, también las de cero accidentes. La proporción se devuelve entre 0 y 1 y queda nula si el denominador es cero. En 2019–2025 el panel devuelve 137.324 accidentes asignados, 125.870 distrito-horas con accidentes y una proporción del 9,77 % sobre 1.288.728 casillas.
