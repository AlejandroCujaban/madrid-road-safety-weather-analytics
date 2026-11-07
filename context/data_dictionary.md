# Diccionario de datos

Fuente: archivos originales y derivado procesado. Los tipos indicados son esperados y deben validarse por año. El original contiene registros de implicados; su granularidad exacta requiere documentación de origen. El derivado contiene filas artificialmente replicadas.

| Campo | Significado | Tipo o unidad | Advertencia |
|---|---|---|---|
| `num_expediente` | Identificador de expediente | Texto | Comprobar unicidad; ausente del derivado. |
| `fecha`, `hora` | Fecha y hora registradas | Fecha dd/MM/yyyy; hora | Comprobar formato, nulos y zona horaria. |
| `cod_distrito`, `distrito` | Código y nombre del distrito | Entero y categoría | El pipeline normaliza nombres por código. |
| `localizacion`, `numero` | Ubicación registrada | Texto | Originales; ubicación precisa potencialmente sensible. |
| `tipo_accidente` | Clase de accidente | Categoría | Validar categorías y nulos por año. |
| `estado_meteorológico` | Condición registrada en el accidente | Categoría | No describe periodos sin accidentes. |
| `tipo_vehiculo`, `tipo_persona` | Tipo de vehículo y papel del implicado | Categorías | Originales; el tipo no identifica un vehículo. |
| `rango_edad`, `sexo` | Atributos del implicado | Categorías | Originales; tratar nulos y privacidad. |
| `cod_lesividad`, `lesividad` | Código y descripción de lesión o asistencia | Código y categoría | Originales; validar categorías antes de agregar gravedad. |
| `coordenada_x_utm`, `coordenada_y_utm` | Coordenadas proyectadas | Numérico, presumiblemente metros | Sistema de referencia exacto pendiente de verificar. |
| `positiva_alcohol`, `positiva_droga` | Resultado registrado de pruebas | Categorías | Nulo no equivale a negativo; el derivado toma el primer valor no nulo. |
| `total_vehiculos` | Máximo entre 1 y número de tipos de vehículo distintos por expediente | Entero derivado | No cuenta vehículos de forma fiable: varios pueden compartir tipo. |

El script de visualización agrupa nublado, nieve y granizo como «Lluvia» y cuenta filas replicadas como accidentes. Debe corregirse antes de interpretar su gráfico. El pipeline toma el primer valor no nulo sin resolver posibles discrepancias y elimina el identificador.

