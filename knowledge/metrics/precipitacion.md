# Indicadores de precipitación por distrito-hora

Usa `panel_distrito_hora` para incluir observaciones con y sin accidentes registrados. `precipitacion` es un agregado municipal de la franja, en milímetros acumulados según el [catálogo de datos](../../docs/dataset.md#meteorología-horaria). Cada fila representa un distrito e instante, de modo que varios distritos pueden aportar observaciones a la misma hora física.

| Categoría | Condición en el panel | Interpretación |
|---|---|---|
| Positiva | `precipitacion > 0` | Valor disponible mayor que cero |
| Cero | `precipitacion = 0` | Se observó cero precipitación |
| Ausente | `precipitacion IS NULL` | Falta una observación agregada disponible |

## Cómo calcular los indicadores de precipitación

Para contar casillas usa `countif(precipitacion > 0)`, `countif(precipitacion = 0)` y `countif(precipitacion IS NULL)`. Al agrupar por las categorías definidas en el `CASE` de [SQL-06](../sql_examples.md#sql-06--accidentes-y-precipitación), calcula:

| Indicador por categoría | Fórmula |
|---|---|
| Distrito-horas | `count(*)` |
| Accidentes registrados | `sum(num_accidentes)` |
| Distrito-horas con accidentes | `countif(label = 1)` |
| Proporción con accidentes | `countif(label = 1)::DOUBLE / count(*)` |

## Cobertura e interpretación de precipitación

En 2019–2025 hay 838.005 distrito-horas sin precipitación disponible, el 65,03 % del total. La cobertura depende de las estaciones asignadas y de las mediciones válidas disponibles en cada franja. El catálogo del proyecto registra asignaciones para 15 de los 21 distritos y meses ausentes en los archivos meteorológicos. Conserva los nulos como categoría de cobertura para comparar.

Compara los totales junto con los denominadores y las proporciones. Las diferencias entre categorías son descriptivas y retrospectivas. El análisis no permite atribuir causalidad a la precipitación.
