# Guía de ejecución local

## Rutas, fases y formatos de salida

Los datos preparados y los modelos se guardan en `data/processed/train/ayuntamiento/` y `data/processed/train/aemet/`. La reproducción se guarda en `data/processed/streaming/ayuntamiento/05-streaming/`.

| Fase | Ayuntamiento | AEMET |
|---|---|---|
| 01 · Fuentes y limpieza | `01.1-pipeline_accident_weather.py` | `01.2-prepare_aemet_stations.py`, después `01.3-download_aemet_daily.py` |
| 02 · Paneles | `02.1-build_district_hour_panel.py` | `02.2-build_aemet_dataset.py`, después `02.3-build_aemet_hourly_panel.py` |
| 03 · Referencias sin meteorología | `03.1-train_ayuntamiento_lr_calendario.py`, `03.3-train_ayuntamiento_rf_calendario.py`, `03.4-train_ayuntamiento_gbt_calendario.py`; recuentos: `03.5-train_ayuntamiento_conteo_diario.py`, `03.6-train_ayuntamiento_conteo_horario.py` | `03.2-train_aemet_lr_estacion.py` |
| 04 · Modelos meteorológicos | `04.1-train_ayuntamiento_lr_meteo.py`, `04.3-train_ayuntamiento_rf_meteo.py`, `04.5-train_ayuntamiento_gbt_meteo.py`; recuentos: `04.7-train_ayuntamiento_conteo_diario_meteo.py`, `04.9-train_ayuntamiento_conteo_horario_meteo.py` | `04.2-train_aemet_lr_meteo.py`, `04.4-train_aemet_lr_estacion_meteo.py`, `04.6-train_aemet_rf_estacion_meteo.py`; recuentos: `04.8-train_aemet_conteo_diario_meteo.py`, `04.10-train_aemet_conteo_horario_meteo.py` |
| 05 · Demostración histórica | `05-streaming.py` con el modelo GBT de calendario de 03.4 | — |

Ejecuta los comandos desde la raíz con `.venv/bin/python src/NOMBRE_DEL_SCRIPT.py`. Activa previamente el entorno y usa Java 11 para Spark. Los árboles de fase 04 necesitan también los resultados de 04.1 para contrastar sus referencias.

Todos los entrenamientos nuevos publican `predicciones_2025.csv`, `metricas.csv` y `metricas.json`, además del modelo recargable. El CSV de predicciones contiene una fila por hora y distrito o estación. `metricas.csv` despliega el informe en columnas `campo` y `valor`. La tabla resumida de todos los modelos sigue en `reports/comparacion_entrenamientos.csv`.

Los CSV usan UTF-8, cabecera y separador `;`. Un campo vacío representa un valor ausente. Las fechas horarias incluyen el offset de Europe/Madrid para distinguir las horas repetidas en otoño. Cada tabla Parquet producida por preparación o evaluación tiene un CSV de consulta. Cada informe público de calidad, cobertura o métricas tiene JSON y CSV. Los archivos de modelo, checkpoints y cachés de respuestas originales conservan los formatos que necesitan Spark y la descarga.

Parquet es la copia de las tablas que Spark utiliza para conservar tipos y leer con eficiencia. JSON permite al código recuperar métricas y controles. Para consultar los datos manualmente abre los CSV. Las carpetas `modelo/`, `RF_A/`, `GBT_A/` y equivalentes contienen los modelos entrenados que Spark puede recargar.

La lectura del diario AEMET admite la carpeta local ` 02-aemet_diario` con espacio inicial. Las ejecuciones nuevas de 02.2 escriben `02-aemet_diario`. Si ambas existen, 02.3 utiliza la carpeta sin espacio.

## Entorno

Desde la raíz del repositorio, con Python 3.10 o superior y Java compatible con PySpark 3.5.7. El batch se ha verificado con Python 3.10 y Java 11.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
java -version
```

Si Java no se detecta, exporta `JAVA_HOME` con la ruta de la instalación de Java 11. Si `SPARK_HOME` apunta a una versión externa de Spark, usa `unset SPARK_HOME` para que PySpark utilice su instalación. Si Spark local no puede resolver el nombre del equipo, prueba `export SPARK_LOCAL_IP=127.0.0.1`.

## Generar y validar el CSV integrado

```bash
python src/01.1-pipeline_accident_weather.py
python src/validate_weather_pipeline.py data/processed/train/ayuntamiento/01-accidentes_meteorologia_ayuntamiento.csv
```

El pipeline lee los CSV de `data/accidentes/`, `data/meteorologia/` y `data/estaciones/`, y aplica `config/districts.json`. Escribe `data/processed/train/ayuntamiento/01-accidentes_meteorologia_ayuntamiento.csv`. Rechaza una ruta de salida que ya exista. Para generar otra copia y validarla:

```bash
python src/01.1-pipeline_accident_weather.py --output data/processed/train/ayuntamiento/01-accidentes_meteorologia_revision.csv
python src/validate_weather_pipeline.py data/processed/train/ayuntamiento/01-accidentes_meteorologia_revision.csv
```

Las opciones `--data-dir` y `--config` permiten seleccionar otra raíz con la misma estructura de entradas y otro archivo de configuración. El validador recibe el CSV como argumento y cuenta las filas totales y las que tienen alguna variable meteorológica.

## Generar y validar el panel distrito-hora

Con el mismo entorno, desde la raíz del repositorio:

```bash
python src/02.1-build_district_hour_panel.py
python src/02.1-build_district_hour_panel.py --validate-only
```

El primer comando lee las fuentes originales, valida el resultado tras releerlo con Spark y guarda el Parquet en `data/processed/train/ayuntamiento/02-panel_distrito_hora/` y el CSV en `data/processed/train/ayuntamiento/02-panel_distrito_hora.csv`. El segundo comprueba el esquema, las claves, las etiquetas, el periodo y la cobertura en una salida ya guardada. La reconciliación con los expedientes de origen se comprueba durante la generación. Para repetir el proceso sin sobrescribir el panel, indica otra ruta con `--output`, también al validarla.

Para exportar solo el CSV a partir del Parquet existente:

```bash
python src/02.1-build_district_hour_panel.py --export-csv
```

El CSV usa UTF-8, separador `;` y campos vacíos para los valores ausentes. El archivo completo supera el límite de 1.048.576 filas por hoja de Excel. Para consultarlo entero, usa un visor de CSV o impórtalo con una consulta que filtre las filas.

## Subfases 01.2, 01.3 y 02.2 — Dataset alternativo AEMET diario

Esta rama es independiente. No reemplaza las fuentes municipales, los CSV 01/02, los modelos ni el streaming. Usa el municipio de Madrid, no la provincia. Reutiliza la consolidación actual de accidentes sin reabrir duplicados.

**Antes de descargar.** Solicita una API key gratuita en [AEMET OpenData](https://opendata.aemet.es/centrodedescargas/altaUsuario). Introduce la clave en la terminal sin escribirla en el código ni enviarla al chat:

```bash
read -rsp "AEMET API key: " AEMET_API_KEY
export AEMET_API_KEY
```

Los dos primeros pasos usan solo la biblioteca estándar de Python; no necesitan Java ni dependencias nuevas. Ambos aceptan `--timeout 120` si AEMET tarda en responder (45 segundos por defecto). La terminal indica servicio, intento y causa: timeout, DNS, certificado o estado HTTP. Un timeout no demuestra que la API key sea incorrecta. Si persiste, comprueba el acceso a AEMET desde otra conexión o reintenta cuando responda el servicio.

**01.2 — Inventario y asignación geográfica.** Consulta el inventario climatológico de AEMET y la cartografía oficial de los 21 distritos en WGS84. Selecciona por coordenadas las estaciones dentro de un único distrito; no filtra por nombre ni incluye estaciones cercanas de otros municipios. Rechaza fronteras ambiguas y coordenadas inválidas de estaciones de la provincia de Madrid para que se revisen explícitamente.

```bash
python src/01.2-prepare_aemet_stations.py
```

Guarda en `data/aemet/01-estaciones/` el catálogo `estaciones_madrid.csv`, el inventario original, la cartografía, una clasificación de exclusiones y `cobertura.json` con los distritos sin estación. Si se interrumpe mientras descarga las fuentes, repite el comando: la caché local oculta conserva el inventario aunque fallen los metadatos. Cuando ya existe un inventario válido en caché, 01.2 lo utiliza directamente para ubicar estaciones y registra `metadatos_inventario: pendientes` si faltan sus metadatos descriptivos. Los metadatos de las observaciones diarias del 01.3 siguen siendo obligatorios. Si ya existe el catálogo final, usa otro `--output`. Para repetir con fuentes locales puedes indicar `--inventario RUTA_JSON --distritos RUTA_GEOJSON`; en ese caso no necesita API key.

**01.3 — Históricos diarios 2019–2026.** Solicita únicamente los indicativos seleccionados de Madrid, en bloques mensuales. Conserva todos los campos originales y los metadatos, con pausas y reintentos limitados.

```bash
python src/01.3-download_aemet_daily.py
```

Se solicita 2019-01-01 a 2026-12-31, pero se limita el extremo final a la fecha de ejecución menos cuatro días por el retardo publicado por AEMET. No se solicitan datos futuros. Esta fecha efectiva queda congelada en `descarga.json` para reanudar la misma instantánea. Repite el mismo comando si se interrumpe: reutiliza los bloques completos y también los datos de meses que llegaron antes de fallar sus metadatos, guardados en `.fuentes/`. Los metadatos válidos se comparten entre meses solo si AEMET devuelve exactamente el mismo enlace. Un bloque se publica únicamente con datos y metadatos válidos; los metadatos pendientes no se sustituyen por un objeto vacío. Para actualizar el periodo disponible o refrescar bloques sin registros usa otro `--output`.

Guarda `data/aemet/02-diarios/diarios_estacion.csv` (UTF-8, separador `;`), los bloques originales y `cobertura.json` con días con/sin registro por estación. Un bloque sin datos se conserva como tal; no se confunde con un error de autenticación, red o cuota. La clave no se guarda en archivos ni se reenvía a los enlaces de datos.

Para una primera prueba corta, usa una salida independiente:

```bash
python src/01.3-download_aemet_daily.py --desde 2019-01-01 --hasta 2019-01-31 --output data/aemet/02-diarios_prueba
```

**02.2 — Accidentes y panel diario con AEMET.** Con el entorno PySpark y Java habitual, ejecuta:

```bash
python src/02.2-build_aemet_dataset.py
```

La salida nueva es `data/processed/train/aemet/02-aemet_diario/`:

| Salida | Contenido |
|---|---|
| `accidentes_aemet_diario.csv` | Una fila por expediente consolidado, sin exportar el identificador, con meteorología AEMET por distrito y fecha. Conserva accidentes sin medición o distrito. |
| `meteorologia_distrito_dia/` | Parquet con medias espaciales por distrito y fecha AEMET, soporte por magnitud e indicadores de Ip/Acum. |
| `panel_distrito_dia/` y `.csv` | Casillas de los 21 distritos entre enero de 2019 y agosto de 2026, con ceros en días sin registros. |
| `calidad.json` | Recuentos, positivas/negativas, nulos y proporciones, fuentes, huellas y decisiones temporales. |

Acepta `--estaciones`, `--diarios` y `--output` para seleccionar otra instantánea. `--desde` y `--hasta` recortan el panel dentro de la cobertura local de accidentes (2019-01-01 a 2026-08-31). No se etiquetan días posteriores como cero. La tabla de accidentes conserva todos los expedientes originales consolidados; el recorte afecta al panel diario.

**Interpretación.** Las estaciones AEMET no cubren necesariamente todos los distritos ni todos los años. Los distritos sin estación quedan sin meteorología: no se les asigna una estación vecina ni se interpola. Para múltiples estaciones se calcula la media de valores numéricos de cada magnitud; la precipitación no se suma entre estaciones. `n_aemet_*` indica cuántas estaciones aportaron el valor. Las mínimas/máximas agregadas son medias de los extremos diarios de las estaciones, no extremos absolutos del distrito.

`Ip` significa menos de 0,1 mm; `Acum` indica precipitación acumulada. Ambos se mantienen en los originales, se dejan como nulos numéricos y se contabilizan aparte mediante `aemet_n_prec_ip` y `aemet_n_prec_acum`. Un `0,0` medido sí se convierte en cero. No hay imputación de valores ausentes.

**Tiempo y uso.** La unión usa la fecha civil del accidente en Europe/Madrid y la etiqueta `fecha` de AEMET sin desplazarla. Es una asociación retrospectiva por etiqueta de fecha: AEMET define `prec` de 07 a 07, y no equivale al día civil local. Se conservan los metadatos para revisar los periodos de cada magnitud antes de modelar. El dataset diario no sustituye al panel horario ni se conecta automáticamente con los entrenamientos o predicciones anticipadas existentes. Para futuros modelos se mantienen 2019–2024 / 2025 / 2026.

**Disponibilidad.** Se recogen todas las estaciones del inventario consultado cuya ubicación está dentro de Madrid y las series que OpenData entrega para ellas. Ese inventario no garantiza reconstruir todas las estaciones cerradas o sus traslados entre 2019 y 2026; las series no publicadas deben solicitarse a AEMET. Ya se ha obtenido el inventario real y se han seleccionado cinco estaciones dentro del municipio (distritos 3, 8, 9, 10 y 21). Los metadatos descriptivos del inventario siguen pendientes de descarga y se indica en `cobertura.json`. La descarga local reúne 13.822 registros estación-día hasta el 20 de noviembre de 2026. El periodo cubierto por los accidentes termina el 31 de agosto.

Validación local: trece pruebas unitarias aprobadas tras los ajustes del cliente HTTP, la recuperación del inventario y la caché de componentes de diarios. Se verifica la recuperación después de fallar metadatos, su reutilización entre meses y el rechazo de respuestas vacías o expiradas. La integración Spark del dataset se verificó previamente con dos pruebas sintéticas. La cartografía oficial contiene los 21 distritos y pasó una comprobación con un punto de control dentro de Retiro y otro fuera del municipio.

Pruebas sintéticas sin API ni datos originales:

```bash
PYTHONPATH=src:tests python -m unittest test_aemet test_aemet_dataset
```

Fuentes: [API oficial](https://opendata.aemet.es/dist/) · [Metadatos diarios](https://opendata.aemet.es/opendata/sh/b3aa9d28) · [FAQ, retardo y condiciones de acceso](https://opendata.aemet.es/centrodedescargas/docs/FAQs150217.pdf) · [Distritos oficiales](https://services-eu1.arcgis.com/UrtTdLP2PYSxwtI6/arcgis/rest/services/L%C3%ADmites_administrativos_oficiales_del_Ayuntamiento_de_Madrid/FeatureServer/2).

## Subfase 02.3 — Panel horario AEMET de años completos

Ejecuta desde la raíz, con Java 11 y el entorno habitual.

```bash
.venv/bin/python src/02.3-build_aemet_hourly_panel.py
```

Lee directamente `data/aemet/02-diarios/diarios_estacion.csv` y el catálogo `data/aemet/01-estaciones/estaciones_madrid.csv`. Se pueden elegir otras fuentes mediante `--diarios` y `--estaciones`, otros años completos con `--desde-anio` y `--hasta-anio`, y otro destino con `--output`.

Publica `data/processed/train/aemet/02.3-aemet_horario/` con `panel_distrito_hora.csv`, su copia Parquet y los informes `calidad.csv` y `calidad.json`. El calendario abarca todos los años 2019–2026, incluidos los días sin medición y los días futuros del calendario. Hay 350.640 filas en los cinco distritos del catálogo, con 70.128 horas físicas por distrito. Europe/Madrid conserva los días de 23 o 25 horas y el CSV incluye el offset.

Se conservan las columnas originales de AEMET y las claves fecha-hora y distrito necesarias para la cuadrícula. Se mantienen los códigos Ip, Acum y Varias en sus campos originales. La columna `pintMax` representa la intensidad de lluvia reconstruida en mm/h. `horaPIntMax` se interpreta como UTC y el pico se sitúa en la franja que contiene esa hora. Se aplica 50 % del pico en la hora anterior, 100 % en la central y 50 % en la posterior, cruzando medianoche cuando corresponda. En solapes se usa el máximo. El equipo acepta cero fuera de esos episodios y también cuando falta una hora concreta, aparece Varias o faltan observaciones. Los valores negativos de intensidad inapreciable no generan un pico positivo.

`prec` conserva la precipitación diaria de 07 a 07, y `sol` conserva la insolación diaria de la fuente. Ambos y los demás campos diarios se repiten como contexto diario de cada fecha local, manteniendo sus ausencias. La ausencia de lluvia se interpreta mediante el supuesto acordado y los valores de insolación siguen siendo los publicados por la fuente.

El CSV meteorológico contiene campos de fuente y claves de cuadrícula. Los modelos incorporan la etiqueta de accidente internamente por distrito y hora desde el panel municipal, cuya cobertura termina en agosto de 2026. Las horas posteriores quedan disponibles en el calendario meteorológico. El entrenamiento utiliza 2019–2024, la validación 2025 y la reserva 2026. La conversión numérica, la imputación por media de entrenamiento y el escalado se ajustan dentro de cada pipeline, después del corte temporal.

## Entrenamientos AEMET por fase

Con el panel compacto de 02.3 y Java 11, ejecuta desde la raíz el modelo que quieras entrenar. Cada comando guarda un pipeline y su `metricas.json` en una carpeta individual de `data/processed/train/aemet/`.

| Paso | Comando | Entradas y algoritmo |
|---|---|---|
| 03.2 | `python src/03.2-train_aemet_lr_estacion.py` | Regresión logística base con el indicativo de estación. |
| 04.2 | `python src/04.2-train_aemet_lr_meteo.py` | Regresión logística con los 13 campos meteorológicos AEMET. |
| 04.4 | `python src/04.4-train_aemet_lr_estacion_meteo.py` | Regresión logística con estación y los 13 campos meteorológicos. |
| 04.6 | `python src/04.6-train_aemet_rf_estacion_meteo.py` | Bosque aleatorio con estación y los 13 campos meteorológicos. |

Las salidas predeterminadas son `03.2-aemet_lr_estacion/`, `04.2-aemet_lr_meteo/`, `04.4-aemet_lr_estacion_meteo/` y `04.6-aemet_rf_estacion_meteo/`. El informe conjunto anterior de `03.1-modelos_aemet/` sigue siendo una fuente válida de resultados históricos. Cada pipeline meteorológico ajusta el escalador con 2019–2024. Los modelos se evalúan en las horas de 2025 al umbral de prevalencia del entrenamiento. El año 2026 queda reservado.

## Tabla comparativa de entrenamientos

Al terminar y publicar sus métricas, cada entrenamiento de las fases 03 y 04 actualiza una fila por **modelo, panel de entrada y año de validación**. Una nueva ejecución con el mismo panel y otra carpeta de salida sustituye la fila con el resultado más reciente. Una ruta de panel distinta conserva una fila propia. Puedes abrir el CSV con separador `;` y consultar el JSON indicado en la columna `metricas`. [Abrir la tabla](../reports/comparacion_entrenamientos.csv)

La columna posicion ordena toda la tabla desde 1, usando PR-AUC de mayor a menor y Brier de menor a mayor si hay empate. Si ambas métricas coinciden, comparten posición. Cada actualización recalcula el podio completo. Es un orden global de métricas y conserva las columnas de muestra y panel para interpretar las distintas coberturas.

El paso 03.1 publica dos filas. historica calcula la frecuencia de accidentes del entrenamiento por distrito, hora y día de la semana. logistica es la regresión logística con distrito y calendario. Ambas se evalúan en las mismas horas de 2025.

Compara los modelos dentro del mismo panel y periodo. En 2025 el Ayuntamiento cubre 21 distritos y AEMET cubre cinco. Para atribuir una diferencia a la fuente meteorológica, los dos modelos tendrían que evaluarse sobre las mismas claves. PR-AUC mide la ordenación del riesgo (mayor es mejor) y Brier el error de las probabilidades (menor es mejor). Precision indica la proporción de alertas acertadas, Recall la de horas positivas detectadas y F1 resume ambas al umbral indicado.

La tabla también puede actualizarse con métricas ya publicadas, sin entrenar ni iniciar Spark. El primer comando incorpora las métricas de ambas ramas dentro de `data/processed/`. El segundo muestra cómo importar una ejecución en una ruta personalizada. En informes anteriores sin ruta de panel registrada puedes añadir `--panel RUTA_DEL_PARQUET` al importar un solo JSON.

```bash
python src/training_comparison.py
python src/training_comparison.py ruta/de/la/ejecucion/metricas.json
```

## Generar los EDA por fuente

Con el entorno virtual activo y las dependencias de requirements.txt instaladas, ejecuta desde la raíz el informe que necesites.

```bash
python src/eda_ayuntamiento.py
python src/eda_aemet.py
```

El EDA del Ayuntamiento lee sus fuentes originales y sus productos preparados. Muestra granularidad, recuentos de lluvia y radiación solar, accidentes, evolución temporal, patrones por distrito, cobertura y etiqueta del panel horario. Su salida es [reports/eda/ayuntamiento/eda.html](../reports/eda/ayuntamiento/eda.html).

El EDA de AEMET lee su catálogo, diarios originales y productos preparados en la rama AEMET. Muestra granularidad, lluvia e insolación, temperaturas diarias, reconstrucción horaria, distribución temporal y distrital, cobertura y accidentes del panel diario de esa rama. Su salida es [reports/eda/aemet/eda.html](../reports/eda/aemet/eda.html).

Cada carpeta publica también resumen_datasets.csv y resumen_datasets.json. Ambos informes incluyen Plotly y funcionan sin conexión. Cada comando funciona con los archivos de su fuente. Los datos de accidentes asociados al contexto AEMET proceden del producto ya preparado de esa rama. Los comandos usan pandas sobre los CSV y funcionan sin iniciar Java o Spark.

Los módulos compartidos de src contienen las lecturas, transformaciones, cálculos y exportaciones utilizados por los comandos manuales. eda_datasets.py comparte las reglas de recuento y la presentación entre los dos EDA. script_modules.py permite cargar los scripts numerados desde otros pasos y desde las pruebas.

## Entrenar y evaluar el modelo base de Spark ML

```bash
python src/03.1-train_ayuntamiento_lr_calendario.py
PYTHONPATH=src python -m unittest discover -s tests -p test_baseline.py
```

Ejecuta el paso 03.1 después de completar 01.1 y 02.1. `03.1-train_ayuntamiento_lr_calendario.py` ejecuta el entrenamiento del modelo base.

El entrenamiento lee `data/processed/train/ayuntamiento/02-panel_distrito_hora/` y ajusta las transformaciones, la regresión logística y las frecuencias históricas con 2019–2024. Evalúa ambas estimaciones en 2025 y reserva 2026. Los predictores son código de distrito, hora local, día de la semana (lunes = 1) y mes. El día de la semana y la hora siguen el calendario de Europe/Madrid. Las dos ocurrencias de una hora repetida comparten predictores y se distinguen por el instante.

La ejecución guarda en `data/processed/train/ayuntamiento/03.1-ayuntamiento_lr_calendario/` el pipeline recargable (`modelo/`), las frecuencias por distrito, hora y día de la semana (`frecuencias_historicas/`), las predicciones por clave (`predicciones_2025/`) y `metricas.json`. El comando acepta `--panel` y `--output` para elegir las rutas. Usa otro directorio de salida para repetir el entrenamiento.

`metricas.json` incluye `anios_entrenamiento` con los seis años de 2019 a 2024, ambos incluidos, `explicaciones` con un glosario breve y `resumen_validacion` con una lectura de los resultados de 2025. Se mantienen las métricas numéricas y los diagnósticos de ajuste de nuevas ejecuciones. No se genera HTML.

Para añadir las explicaciones a una ejecución existente, sin volver a entrenar:

```bash
python src/03.1-train_ayuntamiento_lr_calendario.py --explain-only
```

Puedes indicar otra ruta con `--output`. Se actualiza solo `metricas.json`, conservando los valores calculados; no se reconstruyen diagnósticos de ajuste ausentes.

Para inferencia, carga `modelo/` con `PipelineModel.load` y llama a `transform` sobre un DataFrame con las cuatro columnas predictoras enteras. El segundo elemento de `probability` es la probabilidad de que se registre al menos un accidente. La frecuencia histórica global y el umbral común se guardan en el campo `umbral`. Se clasifica como positiva una probabilidad estrictamente superior al umbral. En la calibración, cada `tramo` de índice `i` representa el intervalo desde `i / 10` hasta `(i + 1) / 10`, con el extremo superior excluido salvo para el último tramo.

El comando de pruebas anterior comprueba solo la fase dos. La prueba sintética comprueba los cortes, las columnas y el recorrido de entrenamiento, evaluación y guardado con recarga.

## Modelos municipales de las fases 03 y 04

Cada script numerado contiene su propio flujo de preparación, entrenamiento, evaluación y guardado; no hay entradas que solo llamen a otro ejecutor. Se comparten las métricas y la transformación meteorológica de `weather_features.py`.

Esta numeración continúa los pasos manuales 01, 02 y 03; no cambia los cortes temporales de la hoja de ruta. Con el entorno virtual activo y Java 11 configurado, ejecuta cada comando por separado. Espera a que termine antes de ejecutar el siguiente.

| Paso | Comando desde la raíz | Modelo | Variables | Salida en `data/processed/train/ayuntamiento/` |
|---|---|---|---|---|
| 04.1 | `python src/04.1-train_ayuntamiento_lr_meteo.py` | LR_METEO: Logistic Regression | Distrito, calendario y meteorología | `04.1-modelo_meteorologico/` |
| 03.3 | `python src/03.3-train_ayuntamiento_rf_calendario.py` | RF_A: Random Forest | Distrito y calendario | `03.3-ayuntamiento_rf_calendario/` |
| 04.3 | `python src/04.3-train_ayuntamiento_rf_meteo.py` | RF_B: Random Forest | Distrito, calendario y meteorología | `04.3-rf_b/` |
| 03.4 | `python src/03.4-train_ayuntamiento_gbt_calendario.py` | GBT_A: Gradient Boosted Trees | Distrito y calendario | `03.4-ayuntamiento_gbt_calendario/` |
| 04.5 | `python src/04.5-train_ayuntamiento_gbt_meteo.py` | GBT_B: Gradient Boosted Trees | Distrito, calendario y meteorología | `04.5-gbt_b/` |

Random Forest combina muchos árboles; GBT añade árboles sucesivos que corrigen errores del conjunto anterior. A significa sin meteorología y B con meteorología. Las variantes con meteorología usan temperatura, precipitación, humedad y viento observados durante la hora objetivo: son experimentos retrospectivos. El tratamiento de ausencias se ajusta solo con entrenamiento y conserva indicadores de medición ausente.

Cada carpeta tiene `metricas.json` con identidad del modelo, variables, seis años de entrenamiento, umbral, explicaciones de las medidas y evaluación de 2025. El paso 04.1 compara con las dos referencias del 03.1. Los árboles base se comparan con las referencias del 03.1. Los árboles con meteorología incorporan además la regresión del 04.1 sobre las mismas claves. No se genera HTML. También se guardan predicciones por distrito y hora; el pipeline recargable queda en `modelo/` para LR_METEO y en `RF_A/`, `RF_B/`, `GBT_A/` o `GBT_B/` para cada árbol.

Los árboles prueban dos configuraciones por variante: RF usa 50 árboles/profundidad 5 o 100/profundidad 10; GBT usa 30 etapas/profundidad 3 o 60/profundidad 5. Se ajustan candidatos con 2019–2023, se elige en 2024 por mayor PR-AUC (menor Brier si empatan) y se reajusta el ganador con los seis años 2019–2024. El JSON guarda los candidatos, sus métricas de 2024 y la configuración elegida; la terminal muestra el modelo en curso y resultados. 2025 solo evalúa y 2026 queda reservado. Semilla 42.

Los árboles base 03.3 y 03.4 se pueden ejecutar después del 03.1. Los árboles meteorológicos municipales 04.3 y 04.5 requieren 04.1. Ejecutar un paso no vuelve a entrenar los anteriores. Cada árbol usa ocho hilos locales y 5 GiB de heap del driver. Para repetir una ejecución, usa `--output` con un directorio nuevo. Los pasos posteriores leen las rutas numeradas predeterminadas de 02.1, 03.1 y 04.1.

Pruebas sintéticas de las etapas meteorológica y de árboles:

```bash
PYTHONPATH=src:tests python -m unittest test_weather test_tree_models
```

Validación local del 24 de noviembre de 2026: las diez pruebas de `PYTHONPATH=src:tests python -m unittest discover -s tests` pasaron, incluidas las de streaming. La suite sintética verifica la imputación meteorológica, la selección temporal, la recarga y la publicación independiente de RF_A, RF_B, GBT_A y GBT_B, incluido el rechazo de salidas existentes. Los resultados reales de entrenamientos anteriores están en la tabla comparativa. Las pruebas sintéticas comprueban el funcionamiento del código y sus salidas.

## Modelos de recuento de las fases 03 y 04

Estos pasos predicen **cuántos** accidentes habrá en un distrito durante un día o una hora, en lugar de si habrá alguno. Leen el panel `02-panel_distrito_hora` del paso 02.1, así que usan exactamente los mismos accidentes y horas que los clasificadores. Ejecútalos después de 02.1; 04.8 y 04.10 necesitan además 02.2.

```bash
python src/03.5-train_ayuntamiento_conteo_diario.py
python src/03.6-train_ayuntamiento_conteo_horario.py
python src/04.7-train_ayuntamiento_conteo_diario_meteo.py --desfase 0
python src/04.8-train_aemet_conteo_diario_meteo.py --desfase 1
python src/04.9-train_ayuntamiento_conteo_horario_meteo.py --desfase 0
python src/04.10-train_aemet_conteo_horario_meteo.py --desfase 0 --distrito 13
PYTHONPATH=src:tests python -m unittest test_count_models
```

- **Periodos.** Entrenamiento 2019–2024 sin marzo de 2020 a junio de 2021 (COVID), validación 2025 para elegir hiperparámetros y 2026 como evaluación final, que no interviene en ninguna elección.
- **Variables.** Distrito, calendario local, festivos de Madrid, tendencia e historial de recuentos que termina en el día u hora anterior. Los pasos 04 añaden meteorología: `--desfase 0` usa la del mismo día u hora (retrospectiva, equivale a un pronóstico perfecto) y `--desfase 1` la del día u hora anterior (disponible al predecir).
- **Meteorología.** 04.7 promedia las estaciones municipales de toda la ciudad por día. 04.9 asigna a cada distrito la estación municipal más cercana con dato en cada hora. 04.8 y 04.10 promedian el diario AEMET de los distritos con estación (salida de 02.2) y, en 04.10, aplican el valor del día a todas sus horas. Las ausencias se imputan con la mediana de entrenamiento y se marcan con `meteo_disponible`.
- **Modelos.** Tres referencias sin modelo y cinco modelos de Spark ML: regresión lineal, GLM de Poisson, árbol, random forest y GBT. Los diarios se eligen por MAE distrito-día y los horarios por devianza de Poisson, porque con muchas horas a cero el MAE favorece predecir siempre 0.
- **Salidas.** Cada paso escribe en `data/processed/train/ayuntamiento/` o `data/processed/train/aemet/` una carpeta con el mejor modelo recargable, `predicciones_2025.parquet/.csv` con todas las predicciones de validación, `ciudad_diaria_2026.csv` y `metricas.json/.csv`. `--distrito N` entrena un solo distrito y añade `-distrito_N` al nombre.
- **Tabla comparativa.** Los pasos horarios con los 21 distritos (03.6, 04.9 y 04.10) añaden una fila por modelo, con nombres como `GLM_CONTEO_A`. La tasa λ se convierte en P(≥1 accidente) = 1 − e^(−λ) y se evalúa con el mismo umbral, PR-AUC y Brier que los clasificadores. Las letras indican la meteorología: A sin ella, B y C municipal de la misma hora o la anterior, D y E AEMET del mismo día o el anterior. Los recuentos diarios y los de un solo distrito no entran en la tabla porque evalúan otra población.

## Comparar el modelo meteorológico con las referencias de 2025

Desde la raíz y con el entorno anterior, ejecuta la fase 2 si aún falta su directorio de salida. Después ejecuta:

```bash
python src/04.1-train_ayuntamiento_lr_meteo.py
```

El comando utiliza el Parquet del panel y las predicciones guardadas de fase 2. Acepta `--panel`, `--baseline` y `--output`. Para repetirlo selecciona otra salida. En `data/processed/train/ayuntamiento/04.1-modelo_meteorologico/` quedan el pipeline recargable, las tres predicciones por distrito e instante, `comparacion.md` y `metricas.json` con calibración, matriz de confusión y número de valores ausentes o inválidos por magnitud. La comparación usa el umbral de fase 2 y todas las casillas de 2025, incluidas las que carecen de mediciones.

La regresión recibe las cuatro columnas de distrito y calendario más temperatura, precipitación, humedad relativa y velocidad del viento de la misma hora. Es un uso retrospectivo. La predicción anticipada requeriría entrenar y evaluar con observaciones previas o pronósticos disponibles al emitir la predicción. La prueba sintética se incluye en el comando del paso 04.

## Paso 05 — Structured Streaming con históricos de 2026

Es una reproducción simulada con Spark Structured Streaming real: usa `readStream`, `writeStream`, ventanas de una hora y dos checkpoints. No es una fuente de accidentes en tiempo real. `05-streaming.py` contiene la producción, el control y la evaluación; `replay_stream.py` contiene las consultas y los consumidores efectivos.

Necesita el panel del 02 y GBT_A del 03.4, con su `metricas.json`. Si falta el modelo, ejecuta primero:

```bash
python src/03.4-train_ayuntamiento_gbt_calendario.py
```

Se utiliza GBT_A porque sus entradas (distrito y calendario) se conocen al inicio de la hora. No se utiliza meteorología observada de la hora futura ni se vuelve a entrenar. Mantiene el umbral fijado con 2019–2024 y deja los resultados reales de 2026 fuera de la emisión de la predicción.

Con el entorno virtual activo y Java 11 configurado, comprueba las entradas sin iniciar Spark ni crear salidas:

```bash
python src/05-streaming.py comprobar 2026-03-15
```

Selecciona un día entre enero y agosto de 2026. Para ver primero dos horas físicas del día:

```bash
python src/05-streaming.py nueva 2026-03-15 --hasta-hora 2
python src/05-streaming.py estado 2026-03-15
```

La salida predeterminada es `data/processed/streaming/ayuntamiento/05-streaming/2026-03-15/`. `nueva` requiere una ruta que no exista. Para repetir desde cero conserva la ejecución anterior y añade `--salida data/processed/streaming/ayuntamiento/05-streaming/2026-03-15-revision` a todos los comandos de esa copia.

Completa la jornada y valida contra el panel batch:

```bash
python src/05-streaming.py reanudar 2026-03-15
python src/05-streaming.py validar 2026-03-15
cat data/processed/streaming/ayuntamiento/05-streaming/2026-03-15/evaluacion.json
```

`--hasta-hora N` indica el total de horas físicas desde medianoche que debe alcanzar la ejecución; al reanudar no significa N horas adicionales. Sin el límite se procesa el día completo. Ctrl+C solicita la parada al terminar la fase en curso; `reanudar` recupera los offsets y el estado. Un directorio admite un único escritor local. La huella del modelo y sus métricas se registra en `ejecucion.json`: si se cambian, se rechaza la reanudación. Las ejecuciones antiguas con manifiesto versión 1 se conservan, pero requieren el código anterior para reanudarse; usa un directorio nuevo con el paso 05.

Al inicio de cada hora simulada se publican 21 probabilidades, una por distrito. Después se revelan los recuentos históricos de esa hora; la consulta los agrega y publica el cierre y el acumulado diario. El productor espera el commit de Spark entre ambas fases. Las horas siguen Europe/Madrid y se representan con instantes absolutos, incluida la jornada de 23 horas del 29 de marzo.

| Salida | Para qué sirve |
|---|---|
| `estado.json` | Avance, hora simulada, ventanas cerradas y accidentes acumulados. Se consulta sin Spark con la acción `estado`. |
| `predicciones/` | Probabilidad y decisión emitidas antes de revelar el resultado de cada hora. |
| `cerradas/` | Accidentes observados, etiqueta, acierto y acumulado por distrito y hora. |
| `checkpoint_calendario/`, `checkpoint_accidentes/` | Offsets y estado necesarios para reanudar; no los edites. |
| `evaluacion.json` | Precision, Recall, F1, PR-AUC, Brier, matriz de confusión y calibración, con explicaciones breves. Se genera con `validar` tras cerrar el día. |

`diferencias_batch = 0` indica que la conciliación por distrito y hora pasó; si encuentra una discrepancia, la validación falla. La evaluación describe solo el tramo reproducido, no el rendimiento en todo 2026. [Estructura de las salidas](dataset.md#salidas-incrementales-de-la-reproducción)

Pruebas sintéticas del calendario, consultas, recuperación, inferencia y evaluación:

```bash
PYTHONPATH=src:tests python -m unittest test_replay test_streaming_flow
```

Validación local del paso 05: cinco pruebas sintéticas aprobadas. Se verificaron ambas consultas con inferencia GBT_A, parada tras una hora, recuperación de checkpoints, conservación de la primera predicción y del identificador de consulta, conciliación de cuatro franjas y rechazo de un artefacto modificado. No se ejecutó la jornada real con el modelo del 03.4, que todavía falta en las salidas locales.

La demostración histórica documentada con la versión anterior cubrió el 15 de marzo, 504 franjas y recuperación entre procesos. No implica que el paso 05 actualizado ya se haya ejecutado con el modelo nuevo y los datos reales; comprueba su estado local mediante los comandos anteriores.


## Verificación de la reorganización

La reorganización inicial pasó 32 pruebas sintéticas y los 17 comandos de fase respondieron a `--help`. La revisión posterior de 02.3 genera 350.640 horas de 2019–2026 completos con lluvia reconstruida. Para repetir las pruebas desde la raíz, con el entorno activado y Java 11 configurado, ejecuta `PYTHONPATH=src:tests python -m unittest discover -s tests`.

La tabla comparativa conserva las evaluaciones históricas. Cada nueva ejecución publica los CSV y modelos en las rutas reorganizadas y actualiza la tabla. Si un modelo anterior ya no está en la copia local, ejecuta su entrenamiento y los pasos de referencia requeridos para recuperarlo.

## Recuentos por dataset en el EDA

Cada comando EDA añade a su informe los registros, lluvia, sol y unidades de los datasets de su fuente. Las salidas resumen_datasets.csv y resumen_datasets.json se guardan junto al HTML de Ayuntamiento o AEMET, con los recuentos, unidades y rutas de origen correspondientes.

Las categorías de precipitación son lluvia positiva o traza Ip, cero identificado y valor sin identificar. Acum y valores ausentes o inválidos se consideran sin identificar cuando falta evidencia de precipitación positiva. El panel AEMET horario utiliza su intensidad reconstruida y los ceros acordados por el equipo.

El recuento solar es independiente y se desglosa en valor positivo, cero y sin identificar. Usa radiación solar municipal e insolación diaria AEMET. La insolación diaria repetida en un panel horario o en accidentes describe el día de contexto. Las categorías de lluvia y sol pueden coincidir. Los datos originales municipales tienen una granularidad diferente y su clasificación meteorológica aparece como «No aplica». Los datasets preparados comparten datos de origen y sus filas no deben sumarse como observaciones independientes.
