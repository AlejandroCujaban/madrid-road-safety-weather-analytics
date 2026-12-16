# Tabla `accidentes`

Registro municipal integrado. Cada fila representa un accidente consolidado. La copia contiene 151.716 filas del 1 de enero de 2019 al 31 de agosto de 2026, con 2026 parcial. Se usa para contar accidentes registrados por fecha, distrito o franja local.

## Esquema de accidentes

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `fecha_accidente` | `DATE` | Fecha civil del accidente en Madrid |
| `hora` | `TIME` | Hora local registrada, sin offset |
| `cod_distrito` | `INTEGER` | Código de distrito |
| `distrito` | `VARCHAR` | Nombre de distrito |
| `estado_meteorológico` | `VARCHAR` | Estado meteorológico anotado en el registro |
| `velocidad_viento` | `DOUBLE` | Velocidad del viento |
| `direccion_viento` | `DOUBLE` | Dirección del viento |
| `temperatura` | `DOUBLE` | Temperatura |
| `humedad_relativa` | `DOUBLE` | Humedad relativa |
| `presion_barometrica` | `DOUBLE` | Presión barométrica |
| `radiacion_solar` | `DOUBLE` | Radiación solar |
| `precipitacion` | `DOUBLE` | Precipitación acumulada de la franja |

Las siete magnitudes numéricas proceden del agregado meteorológico municipal por distrito y hora. El estado anotado es un campo del accidente.

## Claves, nulos y uso de accidentes

El expediente se usa en origen para consolidar y se omite en la tabla. DuckDB carece de clave primaria declarada. Fecha, hora y distrito pueden repetirse, incluso al agrupar por hora entera.

Hay cuatro filas sin código ni nombre de distrito, 17.734 sin estado meteorológico anotado y 105.973 sin precipitación integrada. La fecha y la hora están informadas en toda la copia. Para contar por distrito, conserva el grupo desconocido o declara su exclusión.

`panel_distrito_hora` resume los accidentes asignables por distrito e instante. Usa cada tabla en su granularidad y evita unirlas para calcular totales. No hay un identificador de estación en `accidentes`.

```sql
SELECT count(*) AS accidentes FROM accidentes;
```

Para un intervalo civil o una agrupación por hora local, consulta [SQL-01 y SQL-03](../sql_examples.md).
