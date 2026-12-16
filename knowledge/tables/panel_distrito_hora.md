# Tabla `panel_distrito_hora`

Cuadrícula municipal de 21 distritos y horas físicas. Contiene 1.411.179 filas, una por distrito e instante, desde el 1 de enero de 2019 a las 00:00 hasta el 31 de agosto de 2026 a las 23:00, en `Europe/Madrid`. La cobertura de 2026 es parcial.

## Esquema temporal y de accidentes del panel

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `cod_distrito` | `INTEGER` | Código de distrito |
| `fecha_hora` | `TIMESTAMP WITH TIME ZONE` | Instante de inicio de la hora física |
| `distrito` | `VARCHAR` | Nombre de distrito |
| `hora_del_dia` | `INTEGER` | Hora civil local de 0 a 23 |
| `dia_semana` | `INTEGER` | Día local de la semana, lunes = 1 y domingo = 7 |
| `mes` | `INTEGER` | Mes civil local |
| `anio` | `INTEGER` | Año civil en Madrid |
| `num_accidentes` | `BIGINT` | Accidentes registrados asignados a la casilla |
| `label` | `INTEGER` | 1 si hay al menos un accidente registrado, 0 si no aparece ninguno |

`(cod_distrito, fecha_hora)` es una clave observada única y sin nulos. DuckDB carece de clave primaria declarada. Las dos ocurrencias de la hora repetida de otoño tienen instantes distintos. Para mostrar instantes o derivar fechas locales, fija la zona de la sesión a `Europe/Madrid`.

## Esquema meteorológico del panel

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `velocidad_viento` | `DOUBLE` | Velocidad del viento |
| `direccion_viento` | `DOUBLE` | Dirección del viento, agregada con media circular |
| `temperatura` | `DOUBLE` | Temperatura |
| `humedad_relativa` | `DOUBLE` | Humedad relativa |
| `presion_barometrica` | `DOUBLE` | Presión barométrica |
| `radiacion_solar` | `DOUBLE` | Radiación solar |
| `precipitacion` | `DOUBLE` | Precipitación acumulada de la franja |

Las magnitudes son agregados de las estaciones que aportan mediciones válidas al distrito y la hora. El panel carece de código de estación. Cada `NULL` indica ausencia de un valor agregado disponible. En la copia completa, 914.803 filas tienen precipitación nula.

## Conciliación y uso del panel

`sum(num_accidentes)` suma 151.712 accidentes en toda la copia. En `accidentes` hay cuatro registros adicionales sin distrito asignable. Las tablas comparten código de distrito, que se repite en ambas. Para indicadores de distrito-hora, consulta el panel directamente.

```sql
SELECT countif(label = 1) AS distrito_horas_con_accidentes
FROM panel_distrito_hora WHERE anio BETWEEN 2019 AND 2025;
```
