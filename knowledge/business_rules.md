# Reglas de negocio para consultas municipales

## Unidad de análisis

Un accidente es una fila consolidada de `accidentes`. Una distrito-hora es una fila de `panel_distrito_hora` para un distrito e instante horario. `label = 1` indica al menos un accidente registrado y `label = 0` indica cero registros asignados a la casilla. Este cero refleja la cobertura del registro municipal. El número de accidentes y el número de casillas con accidentes son indicadores distintos.

## Periodo y reloj

La serie de accidentes y el panel cubren los años civiles completos 2019–2025. En 2026 la cobertura termina el 31 de agosto. Usa `anio` para el calendario local del panel y `fecha_accidente` para el de accidentes. El panel usa horas físicas en `Europe/Madrid`. En primavera omite la hora local inexistente y en otoño conserva las dos ocurrencias como instantes distintos. La hora `TIME` del accidente carece de offset y sirve para agrupar por franja del reloj local.

## Distrito, meteorología e interpretación

Los accidentes sin distrito identificado cuentan en el total municipal. Para agrupaciones exhaustivas, conserva el grupo desconocido. Para rankings de distritos identificados, exclúyelo explícitamente. Representar una casilla requiere un distrito y un instante asignables. Unir las tablas solo por distrito multiplica filas porque ambas repiten el código. Usa la tabla cuya granularidad corresponda al indicador.

Un nulo meteorológico significa ausencia de valor disponible. Cero de precipitación es una medición. En comparaciones entre categorías conserva los nulos por separado y acompaña el total absoluto de accidentes con el número de casillas y la proporción con accidentes de cada categoría. Las frecuencias observadas son retrospectivas y no establecen efectos causales.

[Consultas verificadas](sql_examples.md)
