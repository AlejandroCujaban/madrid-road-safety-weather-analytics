# Preprocesado de accidentes

Solo usa los archivos de accidentes (`data/accidentes/accidentes-*.csv`); la meteorología queda fuera. Código: `src/accident_cleaning.py` (transformaciones) y `src/accident_preprocessing.py` (ejecución). Los originales no se modifican.

## Ejecución
Con PySpark (probado con 4.2.0, Python 3.14 y Java 21; el código evita funciones posteriores a 3.5):

```bash
python src/accident_preprocessing.py            # salidas en data/processed/ y reports/preprocesado/
python -m pytest tests/test_accident_cleaning.py
```

Si las salidas ya existen, el programa se detiene sin sobrescribirlas. Se detiene también si se pierde alguna fila, si falta un expediente o si aparece un valor sin grupo asignado.

## Salidas
| Archivo | Unidad | Filas |
|---|---|---|
| `data/processed/accidentes_implicados.parquet` | implicado (fila original) | 355.639 |
| `data/processed/accidentes.parquet` | accidente (`num_expediente`) | 151.716 |
| `reports/preprocesado/resumen_accidentes.json` | recuentos, conflictos y nulos por columna | – |

Se usa Parquet para conservar los tipos (fechas, números, booleanos) para Spark ML.

## Limpieza (tabla de implicados)
- **Ausentes:** `NULL` (hasta 2023) y cadena vacía (desde 2024) pasan a nulo. «Se desconoce» y «Desconocido» se conservan como categoría explícita.
- **Fecha y hora:** `fecha_accidente` (fecha) y `fecha_hora`, hora local sin zona horaria para que los cambios de hora no la desplacen. Se añaden `anio`, `mes`, `dia_semana` (1 = lunes), `fin_de_semana` y `hora_del_dia`. No se marcan festivos.
- **Coordenadas:** coma decimal de 2026 convertida; `#¡VALOR!` (6 filas), ceros y puntos fuera de X 420.000–460.000 / Y 4.460.000–4.500.000 pasan a nulo. Si una coordenada no es válida se anulan las dos. Se eliminan `localizacion` y `numero` (texto libre y dato sensible).
- **Alcohol y drogas:** `alcohol_positivo` S → verdadero, N → falso. `droga_positivo` solo registra positivos: «1» → verdadero y el nulo se mantiene, porque no equivale a negativo.
- Los valores originales se conservan junto a los grupos. No se eliminan las 14.828 filas idénticas: pueden ser implicados distintos con los mismos atributos.

## Agrupaciones
| Variable | Grupos |
|---|---|
| `meteo_grupo` | despejado · nublado · lluvia (débil e intensa) · nieve_granizo · desconocido |
| `vehiculo_grupo` | turismo (incl. todo terreno y cuadriciclos) · motocicleta · ciclomotor · bici_vmp (bicicletas, VMU, patinetes) · autobus · furgoneta_camion (incl. remolques y autocaravana) · otros (maquinaria, tren/tranvía, emergencias, caravana) · desconocido («Sin especificar») |
| `persona_grupo` | conductor · pasajero · peaton (incluye «Peatón (atropello sc)», 2 filas) |
| `edad_grupo` | menor_18 · 18_24 · 25_34 · 35_44 · 45_54 · 55_64 · 65_74 · 75_mas · desconocido |

La correspondencia completa está en `src/accident_cleaning.py`.

## Gravedad
Escala ordinal según las categorías de la DGT (`gravedad`, `gravedad_nivel`):

| Nivel | Categoría | `cod_lesividad` |
|---|---|---|
| 0 | ileso | 14 |
| 1 | leve | 1, 2, 5, 6, 7 |
| 2 | grave | 3 (ingreso > 24 h) |
| 3 | fallecido | 4 (fallecido en 24 h; infraestima los fallecidos a 30 días) |

El código 77 («Se desconoce») y los vacíos quedan como **nulo (desconocido)**. El vacío no equivale al código 14, que existe por separado todos los años; su significado está pendiente de contrastar con la documentación de origen. Afecta al 45 % de los implicados y al 42 % de los accidentes.

## Tabla de accidentes
Una fila por `num_expediente`:
- **Campos del accidente:** fecha, hora, distrito, tipo, estado meteorológico y coordenadas. Si un campo difiere entre implicados pasa a nulo con `conflicto_<campo>`; con los datos actuales no hay ninguno.
- **Implicados:** `n_implicados`, `n_conductores`, `n_pasajeros`, `n_peatones`.
- **Vehículos:** `n_vehiculos` y `n_vehiculos_<grupo>`, contados por conductores (uno por vehículo). Las filas de peatón llevan el vehículo que los atropelló y no se cuentan. 6 accidentes no tienen conductor.
- **Indicadores:** `hay_peaton`, `hay_moto_ciclomotor`, `hay_bici_vmp`, `hay_vehiculo_pesado` (autobús, furgoneta o camión).
- **Alcohol y drogas:** algún positivo → verdadero; para alcohol, si no hay positivos y sí algún negativo → falso.
- **Gravedad (variable de resultado):** `gravedad_max` (peor gravedad conocida), `n_gravedad_conocida` y `grave_o_fallecido` (nulo si no se conoce la de ningún implicado).

| `gravedad_max` | Accidentes |
|---|---|
| ileso | 20.272 |
| leve | 64.366 |
| grave | 3.695 |
| fallecido | 214 |
| desconocida | 63.169 |

`grave_o_fallecido`: 3.909 verdaderos (4,4 % de los 88.547 con gravedad conocida). La peor gravedad conocida puede infraestimar la real si otro implicado tiene la gravedad vacía.

**Para modelar:** las variables de gravedad son el resultado y no deben usarse como predictores. La clase positiva es minoritaria: usar pesos de clase o remuestreo y métricas como F1 o PR-AUC.
