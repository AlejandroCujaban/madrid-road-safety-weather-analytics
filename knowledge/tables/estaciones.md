# Tabla `estaciones`

Catálogo de metadatos de 26 estaciones meteorológicas municipales. Cada fila representa una estación. El catálogo describe ubicación e instrumentación y carece de vigencia temporal explícita y de series de mediciones.

## Identificación de estaciones

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `CÓDIGO` | `VARCHAR` | Código completo de estación |
| `CÓDIGO_CORTO` | `VARCHAR` | Código usado para identificar la estación en los CSV horarios de origen |
| `ESTACION` | `VARCHAR` | Nombre de estación |

## Dirección y coordenadas de estaciones

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `DIRECCION` | `VARCHAR` | Dirección del emplazamiento |
| `LONGITUD_ETRS89` | `VARCHAR` | Longitud ETRS89 en formato angular de texto |
| `LATITUD_ETRS89` | `VARCHAR` | Latitud ETRS89 en formato angular de texto |
| `ALTITUD` | `INTEGER` | Altitud del emplazamiento |
| `COD_VIA` | `VARCHAR` | Código de vía |
| `VIA_CLASE` | `VARCHAR` | Tipo de vía |
| `VIA_PAR` | `VARCHAR` | Partícula del nombre de la vía |
| `VIA_NOMBRE` | `VARCHAR` | Nombre de vía |
| `NUM_VIA` | `VARCHAR` | Número de vía conservado como texto |
| `COORDENADA_X_ETRS89` | `DOUBLE` | Coordenada proyectada X |
| `COORDENADA_Y_ETRS89` | `DOUBLE` | Coordenada proyectada Y |
| `LONGITUD` | `DOUBLE` | Longitud geográfica decimal |
| `LATITUD` | `DOUBLE` | Latitud geográfica decimal |

## Indicadores de instrumentación de estaciones

| Columna | Tipo DuckDB | Significado |
|---|---|---|
| `VV (81)` | `VARCHAR` | Marca de velocidad del viento |
| `DV (82)` | `VARCHAR` | Marca de dirección del viento |
| `T (83)` | `VARCHAR` | Marca de temperatura |
| `HR (86)` | `VARCHAR` | Marca de humedad relativa |
| `PB (87)` | `VARCHAR` | Marca de presión barométrica |
| `RS (88)` | `VARCHAR` | Marca de radiación solar |
| `P (89)` | `VARCHAR` | Marca de precipitación |

`X` indica que el catálogo marca esa magnitud. Un `NULL` indica que la marca está vacía. La marca describe el inventario y no acredita una medición en alguna fecha. También hay nulos en `COD_VIA`, `VIA_PAR` y `NUM_VIA`.

## Claves, relaciones y uso de estaciones

`CÓDIGO` y `CÓDIGO_CORTO` son únicos y no nulos en la copia. DuckDB carece de claves primarias y foráneas declaradas. La asignación a distritos se realiza durante el procesamiento con [la configuración de estaciones](../../config/districts.json). El catálogo DuckDB carece de código de distrito. Las tablas de accidentes y panel carecen de código de estación.

```sql
SELECT count(*) AS estaciones, countif("P (89)" = 'X') AS con_marca_precipitacion
FROM estaciones;
```
