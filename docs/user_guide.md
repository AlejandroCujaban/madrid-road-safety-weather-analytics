# Guía de ejecución local

## Rutas, fases y formatos de salida

Los datos preparados y los modelos se guardan en `data/processed/train/ayuntamiento/` y `data/processed/train/aemet/`. La reproducción Poisson se guarda en `data/processed/streaming/ayuntamiento/05-streaming-poisson/`; GBT conserva `05-streaming/`.

| Fase | Ayuntamiento | AEMET |
|---|---|---|
| 01 · Fuentes y limpieza | `01.1-pipeline_accident_weather.py` | `01.2-prepare_aemet_stations.py`, después `01.3-download_aemet_daily.py` |
| 02 · Paneles | `02.1-build_district_hour_panel.py` | `02.2-build_aemet_dataset.py`, después `02.3-build_aemet_hourly_panel.py` |
| 03 · Referencias sin meteorología | `03.1-train_ayuntamiento_lr_calendario.py`, `03.3-train_ayuntamiento_rf_calendario.py`, `03.4-train_ayuntamiento_gbt_calendario.py`; recuentos: `03.5-train_ayuntamiento_conteo_diario.py`, `03.6-train_ayuntamiento_conteo_horario.py` | `03.2-train_aemet_lr_estacion.py` |
| 04 · Modelos meteorológicos | `04.1-train_ayuntamiento_lr_meteo.py`, `04.3-train_ayuntamiento_rf_meteo.py`, `04.5-train_ayuntamiento_gbt_meteo.py`; recuentos: `04.7-train_ayuntamiento_conteo_diario_meteo.py`, `04.9-train_ayuntamiento_conteo_horario_meteo.py` | `04.2-train_aemet_lr_meteo.py`, `04.4-train_aemet_lr_estacion_meteo.py`, `04.6-train_aemet_rf_estacion_meteo.py`; recuentos: `04.8-train_aemet_conteo_diario_meteo.py`, `04.10-train_aemet_conteo_horario_meteo.py` |
| 05 · Demostración histórica | `05-streaming.py` con Poisson A de 03.6; `--modelo gbt` conserva 03.4 | — |

Ejecuta los comandos desde la raíz con `.venv/bin/python src/backend/NOMBRE_DEL_SCRIPT.py`. Activa previamente el entorno y usa Java 11 para Spark. Los árboles de fase 04 necesitan también los resultados de 04.1 para contrastar sus referencias.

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
python src/backend/01.1-pipeline_accident_weather.py
python src/backend/validate_weather_pipeline.py data/processed/train/ayuntamiento/01-accidentes_meteorologia_ayuntamiento.csv
```

El pipeline lee los CSV de `data/accidentes/`, `data/meteorologia/` y `data/estaciones/`, y aplica `config/districts.json`. Escribe `data/processed/train/ayuntamiento/01-accidentes_meteorologia_ayuntamiento.csv`. Rechaza una ruta de salida que ya exista. Para generar otra copia y validarla:

```bash
python src/backend/01.1-pipeline_accident_weather.py --output data/processed/train/ayuntamiento/01-accidentes_meteorologia_revision.csv
python src/backend/validate_weather_pipeline.py data/processed/train/ayuntamiento/01-accidentes_meteorologia_revision.csv
```

Las opciones `--data-dir` y `--config` permiten seleccionar otra raíz con la misma estructura de entradas y otro archivo de configuración. El validador recibe el CSV como argumento y cuenta las filas totales y las que tienen alguna variable meteorológica.

## Generar y validar el panel distrito-hora

Con el mismo entorno, desde la raíz del repositorio:

```bash
python src/backend/02.1-build_district_hour_panel.py
python src/backend/02.1-build_district_hour_panel.py --validate-only
```

El primer comando lee las fuentes originales, valida el resultado tras releerlo con Spark y guarda el Parquet en `data/processed/train/ayuntamiento/02-panel_distrito_hora/` y el CSV en `data/processed/train/ayuntamiento/02-panel_distrito_hora.csv`. El segundo comprueba el esquema, las claves, las etiquetas, el periodo y la cobertura en una salida ya guardada. La reconciliación con los expedientes de origen se comprueba durante la generación. Para repetir el proceso sin sobrescribir el panel, indica otra ruta con `--output`, también al validarla.

Para exportar solo el CSV a partir del Parquet existente:

```bash
python src/backend/02.1-build_district_hour_panel.py --export-csv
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
python src/backend/01.2-prepare_aemet_stations.py
```

Guarda en `data/aemet/01-estaciones/` el catálogo `estaciones_madrid.csv`, el inventario original, la cartografía, una clasificación de exclusiones y `cobertura.json` con los distritos sin estación. Si se interrumpe mientras descarga las fuentes, repite el comando: la caché local oculta conserva el inventario aunque fallen los metadatos. Cuando ya existe un inventario válido en caché, 01.2 lo utiliza directamente para ubicar estaciones y registra `metadatos_inventario: pendientes` si faltan sus metadatos descriptivos. Los metadatos de las observaciones diarias del 01.3 siguen siendo obligatorios. Si ya existe el catálogo final, usa otro `--output`. Para repetir con fuentes locales puedes indicar `--inventario RUTA_JSON --distritos RUTA_GEOJSON`; en ese caso no necesita API key.

**01.3 — Históricos diarios 2019–2026.** Solicita únicamente los indicativos seleccionados de Madrid, en bloques mensuales. Conserva todos los campos originales y los metadatos, con pausas y reintentos limitados.

```bash
python src/backend/01.3-download_aemet_daily.py
```

Se solicita 2019-01-01 a 2026-12-31, pero se limita el extremo final a la fecha de ejecución menos cuatro días por el retardo publicado por AEMET. No se solicitan datos futuros. Esta fecha efectiva queda congelada en `descarga.json` para reanudar la misma instantánea. Repite el mismo comando si se interrumpe: reutiliza los bloques completos y también los datos de meses que llegaron antes de fallar sus metadatos, guardados en `.fuentes/`. Los metadatos válidos se comparten entre meses solo si AEMET devuelve exactamente el mismo enlace. Un bloque se publica únicamente con datos y metadatos válidos; los metadatos pendientes no se sustituyen por un objeto vacío. Para actualizar el periodo disponible o refrescar bloques sin registros usa otro `--output`.

Guarda `data/aemet/02-diarios/diarios_estacion.csv` (UTF-8, separador `;`), los bloques originales y `cobertura.json` con días con/sin registro por estación. Un bloque sin datos se conserva como tal; no se confunde con un error de autenticación, red o cuota. La clave no se guarda en archivos ni se reenvía a los enlaces de datos.

Para una primera prueba corta, usa una salida independiente:

```bash
python src/backend/01.3-download_aemet_daily.py --desde 2019-01-01 --hasta 2019-01-31 --output data/aemet/02-diarios_prueba
```

**02.2 — Accidentes y panel diario con AEMET.** Con el entorno PySpark y Java habitual, ejecuta:

```bash
python src/backend/02.2-build_aemet_dataset.py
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
PYTHONPATH=src/backend:src/frontend:tests python -m unittest test_aemet test_aemet_dataset
```

Fuentes: [API oficial](https://opendata.aemet.es/dist/) · [Metadatos diarios](https://opendata.aemet.es/opendata/sh/b3aa9d28) · [FAQ, retardo y condiciones de acceso](https://opendata.aemet.es/centrodedescargas/docs/FAQs150217.pdf) · [Distritos oficiales](https://services-eu1.arcgis.com/UrtTdLP2PYSxwtI6/arcgis/rest/services/L%C3%ADmites_administrativos_oficiales_del_Ayuntamiento_de_Madrid/FeatureServer/2).

## Subfase 02.3 — Panel horario AEMET de años completos

Ejecuta desde la raíz, con Java 11 y el entorno habitual.

```bash
.venv/bin/python src/backend/02.3-build_aemet_hourly_panel.py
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
| 03.2 | `python src/backend/03.2-train_aemet_lr_estacion.py` | Regresión logística base con el indicativo de estación. |
| 04.2 | `python src/backend/04.2-train_aemet_lr_meteo.py` | Regresión logística con los 13 campos meteorológicos AEMET. |
| 04.4 | `python src/backend/04.4-train_aemet_lr_estacion_meteo.py` | Regresión logística con estación y los 13 campos meteorológicos. |
| 04.6 | `python src/backend/04.6-train_aemet_rf_estacion_meteo.py` | Bosque aleatorio con estación y los 13 campos meteorológicos. |

Las salidas predeterminadas son `03.2-aemet_lr_estacion/`, `04.2-aemet_lr_meteo/`, `04.4-aemet_lr_estacion_meteo/` y `04.6-aemet_rf_estacion_meteo/`. El informe conjunto anterior de `03.1-modelos_aemet/` sigue siendo una fuente válida de resultados históricos. Cada pipeline meteorológico ajusta el escalador con 2019–2024. Los modelos se evalúan en las horas de 2025 al umbral de prevalencia del entrenamiento. El año 2026 queda reservado.

## Tabla comparativa de entrenamientos

Al terminar y publicar sus métricas, cada entrenamiento de las fases 03 y 04 actualiza una fila por **modelo, panel de entrada y año de validación**. Una nueva ejecución con el mismo panel y otra carpeta de salida sustituye la fila con el resultado más reciente. Una ruta de panel distinta conserva una fila propia. Puedes abrir el CSV con separador `;` y consultar el JSON indicado en la columna `metricas`. [Abrir la tabla](../reports/comparacion_entrenamientos.csv)

La columna posicion ordena toda la tabla desde 1, usando PR-AUC de mayor a menor y Brier de menor a mayor si hay empate. Si ambas métricas coinciden, comparten posición. Cada actualización recalcula el podio completo. Es un orden global de métricas y conserva las columnas de muestra y panel para interpretar las distintas coberturas.

El paso 03.1 publica dos filas. historica calcula la frecuencia de accidentes del entrenamiento por distrito, hora y día de la semana. logistica es la regresión logística con distrito y calendario. Ambas se evalúan en las mismas horas de 2025.

Compara los modelos dentro del mismo panel y periodo. En 2025 el Ayuntamiento cubre 21 distritos y AEMET cubre cinco. Para atribuir una diferencia a la fuente meteorológica, los dos modelos tendrían que evaluarse sobre las mismas claves. PR-AUC mide la ordenación del riesgo (mayor es mejor) y Brier el error de las probabilidades (menor es mejor). Precision indica la proporción de alertas acertadas, Recall la de horas positivas detectadas y F1 resume ambas al umbral indicado.

La tabla también puede actualizarse con métricas ya publicadas, sin entrenar ni iniciar Spark. El primer comando incorpora las métricas de ambas ramas dentro de `data/processed/`. El segundo muestra cómo importar una ejecución en una ruta personalizada. En informes anteriores sin ruta de panel registrada puedes añadir `--panel RUTA_DEL_PARQUET` al importar un solo JSON.

```bash
python src/backend/training_comparison.py
python src/backend/training_comparison.py ruta/de/la/ejecucion/metricas.json
```

## Generar los EDA por fuente

Con el entorno virtual activo y las dependencias de requirements.txt instaladas, ejecuta desde la raíz el informe que necesites.

```bash
python src/backend/eda_ayuntamiento.py
python src/backend/eda_aemet.py
```

El EDA del Ayuntamiento lee sus fuentes originales y sus productos preparados. Muestra granularidad, recuentos de lluvia y radiación solar, accidentes, evolución temporal, patrones por distrito, cobertura y etiqueta del panel horario. Su salida es [reports/eda/ayuntamiento/eda.html](../reports/eda/ayuntamiento/eda.html).

El EDA de AEMET lee su catálogo, diarios originales y productos preparados en la rama AEMET. Muestra granularidad, lluvia e insolación, temperaturas diarias, reconstrucción horaria, distribución temporal y distrital, cobertura y accidentes del panel diario de esa rama. Su salida es [reports/eda/aemet/eda.html](../reports/eda/aemet/eda.html).

Cada carpeta publica también resumen_datasets.csv y resumen_datasets.json. Ambos informes incluyen Plotly y funcionan sin conexión. Cada comando funciona con los archivos de su fuente. Los datos de accidentes asociados al contexto AEMET proceden del producto ya preparado de esa rama. Los comandos usan pandas sobre los CSV y funcionan sin iniciar Java o Spark.

Los módulos compartidos de src contienen las lecturas, transformaciones, cálculos y exportaciones utilizados por los comandos manuales. eda_datasets.py comparte las reglas de recuento y la presentación entre los dos EDA. script_modules.py permite cargar los scripts numerados desde otros pasos y desde las pruebas.

## Entrenar y evaluar el modelo base de Spark ML

```bash
python src/backend/03.1-train_ayuntamiento_lr_calendario.py
PYTHONPATH=src/backend:src/frontend python -m unittest discover -s tests -p test_baseline.py
```

Ejecuta el paso 03.1 después de completar 01.1 y 02.1. `03.1-train_ayuntamiento_lr_calendario.py` ejecuta el entrenamiento del modelo base.

El entrenamiento lee `data/processed/train/ayuntamiento/02-panel_distrito_hora/` y ajusta las transformaciones, la regresión logística y las frecuencias históricas con 2019–2024. Evalúa ambas estimaciones en 2025 y reserva 2026. Los predictores son código de distrito, hora local, día de la semana (lunes = 1) y mes. El día de la semana y la hora siguen el calendario de Europe/Madrid. Las dos ocurrencias de una hora repetida comparten predictores y se distinguen por el instante.

La ejecución guarda en `data/processed/train/ayuntamiento/03.1-ayuntamiento_lr_calendario/` el pipeline recargable (`modelo/`), las frecuencias por distrito, hora y día de la semana (`frecuencias_historicas/`), las predicciones por clave (`predicciones_2025/`) y `metricas.json`. El comando acepta `--panel` y `--output` para elegir las rutas. Usa otro directorio de salida para repetir el entrenamiento.

`metricas.json` incluye `anios_entrenamiento` con los seis años de 2019 a 2024, ambos incluidos, `explicaciones` con un glosario breve y `resumen_validacion` con una lectura de los resultados de 2025. Se mantienen las métricas numéricas y los diagnósticos de ajuste de nuevas ejecuciones. No se genera HTML.

Para añadir las explicaciones a una ejecución existente, sin volver a entrenar:

```bash
python src/backend/03.1-train_ayuntamiento_lr_calendario.py --explain-only
```

Puedes indicar otra ruta con `--output`. Se actualiza solo `metricas.json`, conservando los valores calculados; no se reconstruyen diagnósticos de ajuste ausentes.

Para inferencia, carga `modelo/` con `PipelineModel.load` y llama a `transform` sobre un DataFrame con las cuatro columnas predictoras enteras. El segundo elemento de `probability` es la probabilidad de que se registre al menos un accidente. La frecuencia histórica global y el umbral común se guardan en el campo `umbral`. Se clasifica como positiva una probabilidad estrictamente superior al umbral. En la calibración, cada `tramo` de índice `i` representa el intervalo desde `i / 10` hasta `(i + 1) / 10`, con el extremo superior excluido salvo para el último tramo.

El comando de pruebas anterior comprueba solo la fase dos. La prueba sintética comprueba los cortes, las columnas y el recorrido de entrenamiento, evaluación y guardado con recarga.

## Modelos municipales de las fases 03 y 04

Cada script numerado contiene su propio flujo de preparación, entrenamiento, evaluación y guardado; no hay entradas que solo llamen a otro ejecutor. Se comparten las métricas y la transformación meteorológica de `weather_features.py`.

Esta numeración continúa los pasos manuales 01, 02 y 03; no cambia los cortes temporales de la hoja de ruta. Con el entorno virtual activo y Java 11 configurado, ejecuta cada comando por separado. Espera a que termine antes de ejecutar el siguiente.

| Paso | Comando desde la raíz | Modelo | Variables | Salida en `data/processed/train/ayuntamiento/` |
|---|---|---|---|---|
| 04.1 | `python src/backend/04.1-train_ayuntamiento_lr_meteo.py` | LR_METEO: Logistic Regression | Distrito, calendario y meteorología | `04.1-modelo_meteorologico/` |
| 03.3 | `python src/backend/03.3-train_ayuntamiento_rf_calendario.py` | RF_A: Random Forest | Distrito y calendario | `03.3-ayuntamiento_rf_calendario/` |
| 04.3 | `python src/backend/04.3-train_ayuntamiento_rf_meteo.py` | RF_B: Random Forest | Distrito, calendario y meteorología | `04.3-rf_b/` |
| 03.4 | `python src/backend/03.4-train_ayuntamiento_gbt_calendario.py` | GBT_A: Gradient Boosted Trees | Distrito y calendario | `03.4-ayuntamiento_gbt_calendario/` |
| 04.5 | `python src/backend/04.5-train_ayuntamiento_gbt_meteo.py` | GBT_B: Gradient Boosted Trees | Distrito, calendario y meteorología | `04.5-gbt_b/` |

Random Forest combina muchos árboles; GBT añade árboles sucesivos que corrigen errores del conjunto anterior. A significa sin meteorología y B con meteorología. Las variantes con meteorología usan temperatura, precipitación, humedad y viento observados durante la hora objetivo: son experimentos retrospectivos. El tratamiento de ausencias se ajusta solo con entrenamiento y conserva indicadores de medición ausente.

Cada carpeta tiene `metricas.json` con identidad del modelo, variables, seis años de entrenamiento, umbral, explicaciones de las medidas y evaluación de 2025. El paso 04.1 compara con las dos referencias del 03.1. Los árboles base se comparan con las referencias del 03.1. Los árboles con meteorología incorporan además la regresión del 04.1 sobre las mismas claves. No se genera HTML. También se guardan predicciones por distrito y hora; el pipeline recargable queda en `modelo/` para LR_METEO y en `RF_A/`, `RF_B/`, `GBT_A/` o `GBT_B/` para cada árbol.

Los árboles prueban dos configuraciones por variante: RF usa 50 árboles/profundidad 5 o 100/profundidad 10; GBT usa 30 etapas/profundidad 3 o 60/profundidad 5. Se ajustan candidatos con 2019–2023, se elige en 2024 por mayor PR-AUC (menor Brier si empatan) y se reajusta el ganador con los seis años 2019–2024. El JSON guarda los candidatos, sus métricas de 2024 y la configuración elegida; la terminal muestra el modelo en curso y resultados. 2025 solo evalúa y 2026 queda reservado. Semilla 42.

Los árboles base 03.3 y 03.4 se pueden ejecutar después del 03.1. Los árboles meteorológicos municipales 04.3 y 04.5 requieren 04.1. Ejecutar un paso no vuelve a entrenar los anteriores. Cada árbol usa ocho hilos locales y 5 GiB de heap del driver. Para repetir una ejecución, usa `--output` con un directorio nuevo. Los pasos posteriores leen las rutas numeradas predeterminadas de 02.1, 03.1 y 04.1.

Pruebas sintéticas de las etapas meteorológica y de árboles:

```bash
PYTHONPATH=src/backend:src/frontend:tests python -m unittest test_weather test_tree_models
```

Validación local del 24 de noviembre de 2026: las diez pruebas de `PYTHONPATH=src/backend:src/frontend:tests python -m unittest discover -s tests` pasaron, incluidas las de streaming. La suite sintética verifica la imputación meteorológica, la selección temporal, la recarga y la publicación independiente de RF_A, RF_B, GBT_A y GBT_B, incluido el rechazo de salidas existentes. Los resultados reales de entrenamientos anteriores están en la tabla comparativa. Las pruebas sintéticas comprueban el funcionamiento del código y sus salidas.

## Modelos de recuento de las fases 03 y 04

Estos pasos predicen **cuántos** accidentes habrá en un distrito durante un día o una hora, en lugar de si habrá alguno. Leen el panel `02-panel_distrito_hora` del paso 02.1, así que usan exactamente los mismos accidentes y horas que los clasificadores. Ejecútalos después de 02.1; 04.8 y 04.10 necesitan además 02.2.

```bash
python src/backend/03.5-train_ayuntamiento_conteo_diario.py
python src/backend/03.6-train_ayuntamiento_conteo_horario.py
python src/backend/04.7-train_ayuntamiento_conteo_diario_meteo.py --desfase 0
python src/backend/04.8-train_aemet_conteo_diario_meteo.py --desfase 1
python src/backend/04.9-train_ayuntamiento_conteo_horario_meteo.py --desfase 0
python src/backend/04.10-train_aemet_conteo_horario_meteo.py --desfase 0 --distrito 13
PYTHONPATH=src/backend:src/frontend:tests python -m unittest test_count_models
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
python src/backend/04.1-train_ayuntamiento_lr_meteo.py
```

El comando utiliza el Parquet del panel y las predicciones guardadas de fase 2. Acepta `--panel`, `--baseline` y `--output`. Para repetirlo selecciona otra salida. En `data/processed/train/ayuntamiento/04.1-modelo_meteorologico/` quedan el pipeline recargable, las tres predicciones por distrito e instante, `comparacion.md` y `metricas.json` con calibración, matriz de confusión y número de valores ausentes o inválidos por magnitud. La comparación usa el umbral de fase 2 y todas las casillas de 2025, incluidas las que carecen de mediciones.

La regresión recibe las cuatro columnas de distrito y calendario más temperatura, precipitación, humedad relativa y velocidad del viento de la misma hora. Es un uso retrospectivo. La predicción anticipada requeriría entrenar y evaluar con observaciones previas o pronósticos disponibles al emitir la predicción. La prueba sintética se incluye en el comando del paso 04.

## Paso 05 — Structured Streaming con históricos de 2026

Es una reproducción histórica con `readStream`, `writeStream`, ventanas de una hora y dos checkpoints. El modelo por defecto es **GLM_CONTEO_A**, Poisson horario sin meteorología contemporánea. Se selecciona por sus resultados de 2025, no por el día de 2026 reproducido. El ganador retrospectivo B usa meteorología de la misma hora y no se utiliza para anticipar.

Necesita el panel 02.1 y el artefacto de 03.6. Si falta este último, permite reproducir solo la familia Poisson con la misma preparación y sus dos valores de regularización originales:

```bash
python src/backend/03.6-train_ayuntamiento_conteo_horario.py --solo-poisson
```

Este entrenamiento mantiene 2019–2024 sin marzo de 2020 a junio de 2021, elige regularización en 2025 y no utiliza 2026 para elegir. Guarda `modelo/` y `metricas.json` en `data/processed/train/ayuntamiento/03.6-ayuntamiento_conteo_horario/`. Rechaza una salida existente; no vuelvas a entrenar si ya está disponible. Sin `--solo-poisson`, los scripts de recuento conservan las cinco familias.

Desde la raíz, con el entorno virtual y Java 11:

```bash
source .venv/bin/activate
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64
export SPARK_LOCAL_IP=127.0.0.1
unset SPARK_HOME
python src/backend/05-streaming.py comprobar 2026-03-15
python src/backend/05-streaming.py nueva 2026-03-15 --hasta-hora 2
python src/backend/05-streaming.py estado 2026-03-15
python src/backend/05-streaming.py reanudar 2026-03-15 --hasta-hora 3
python src/backend/05-streaming.py reanudar 2026-03-15
python src/backend/05-streaming.py validar 2026-03-15
cat data/processed/streaming/ayuntamiento/05-streaming-poisson/2026-03-15/evaluacion.json
```

`--hasta-hora 3` significa tres horas totales desde medianoche. Sin límite, `reanudar` completa el día. La salida por defecto es `data/processed/streaming/ayuntamiento/05-streaming-poisson/AAAA-MM-DD/`. `nueva` exige que no exista. Para repetir, elige otra `--salida` y úsala en todos los comandos; no borres ejecuciones anteriores. La ruta Java corresponde al entorno Linux local y puede variar en otro equipo.

**Cómo se construyen las entradas.** Antes de iniciar las consultas se congela una semilla completa de 35 días físicos anteriores a la primera hora del día. Son como máximo 17.640 casillas agregadas, sin registros personales. Después, cada emisión incorpora únicamente los cierres ya publicados de horas anteriores. Se reproducen exactamente las variables de `hourly_history`: retardos de 1, 24 y 168 horas, medias de 24 horas, cuatro semanas equivalentes, últimas 28 observaciones de la misma hora local y media de ciudad. Se incluyen calendario, festivos y tendencia. Los 35 días cubren las ventanas locales también tras el cambio de hora de marzo.

**Emisión y observación.** En t se publican las 21 predicciones antes de revelar los accidentes de t. Poisson produce `recuento_esperado = λ`, que se convierte en `probabilidad = 1 − exp(−λ)` y se compara con el umbral común 0,096036. `historial_hasta = t − 3600` permite auditar el corte. No se utiliza meteorología de t ni se reentrena en streaming. La simulación supone que el recuento de una hora está disponible al cerrarla; un despliegue real tendría que considerar el retraso de publicación.

**Recuperación.** Los checkpoints conservan progreso y estado; el historial se reconstruye con la copia congelada y los cierres confirmados. Se verifica la huella de la semilla y del modelo. La publicación es idempotente frente a repetir micro-lotes. No se permite reanudar con otro modelo ni convertir una ejecución GBT existente a Poisson.

**Compatibilidad GBT.** Para consultar o reanudar las ejecuciones anteriores utiliza su misma salida y `--modelo gbt`:

```bash
python src/backend/05-streaming.py reanudar 2026-03-15 --modelo gbt --salida data/processed/streaming/presentacion_01
python src/backend/05-streaming.py validar 2026-03-15 --modelo gbt --salida data/processed/streaming/presentacion_01
```

| Salida | Lectura |
|---|---|
| `estado.json` | Modelo, hora simulada, horas emitidas y cerradas, casillas, accidentes y mensajes internos. |
| `predicciones/` | Recuento esperado, probabilidad, decisión, modelo e instante límite del historial. |
| `cerradas/` | Predicción anterior más recuento observado, etiqueta, acierto y acumulado del distrito. |
| `historial/` | Semilla congelada y huella. No modificarla. |
| `checkpoint_calendario/`, `checkpoint_accidentes/` | Estado interno de Spark; no editar. |
| `evaluacion.json` | Conciliación y métricas tras completar el día. `diferencias_batch = 0` no significa predicciones perfectas. |

**Resultados comprobados el 1 de diciembre de 2026.** Poisson en `data/processed/streaming/presentacion_poisson/`: 24 horas, 504 casillas, 46 accidentes en 44 casillas positivas y cero diferencias batch. Matriz: TP 22, FP 166, TN 294, FN 22; precision 11,70 %, recall 50,00 %, PR-AUC 0,14620 y Brier 0,07846. GBT en el mismo día conserva PR-AUC 0,15437 y Brier 0,07823: Poisson no mejora todas las métricas de esta jornada, aunque fue mejor en 2025. No se cambia la elección usando el día de demostración.

Pruebas reproducibles:

```bash
PYTHONPATH=src/backend:src/frontend:tests python -m unittest test_replay test_streaming_flow test_poisson_streaming
```

Las pruebas nuevas contrastan el historial con Spark batch en los cambios de hora de marzo y octubre, ignoran cierres presentes y futuros, rechazan meteorología contemporánea y verifican dos consultas reales con parada, recuperación, conversión probabilística y rechazo de semilla alterada.

La suite completa del 1 de diciembre de 2026 pasó las 57 pruebas con PySpark 3.5.7 y Java 11: `PYTHONPATH=src/backend:src/frontend:tests python -m unittest discover -s tests`.


## Verificación de la reorganización

La reorganización inicial pasó 32 pruebas sintéticas y los 17 comandos de fase respondieron a `--help`. La revisión posterior de 02.3 genera 350.640 horas de 2019–2026 completos con lluvia reconstruida. Para repetir las pruebas desde la raíz, con el entorno activado y Java 11 configurado, ejecuta `PYTHONPATH=src/backend:src/frontend:tests python -m unittest discover -s tests`.

La tabla comparativa conserva las evaluaciones históricas. Cada nueva ejecución publica los CSV y modelos en las rutas reorganizadas y actualiza la tabla. Si un modelo anterior ya no está en la copia local, ejecuta su entrenamiento y los pasos de referencia requeridos para recuperarlo.

## Recuentos por dataset en el EDA

Cada comando EDA añade a su informe los registros, lluvia, sol y unidades de los datasets de su fuente. Las salidas resumen_datasets.csv y resumen_datasets.json se guardan junto al HTML de Ayuntamiento o AEMET, con los recuentos, unidades y rutas de origen correspondientes.

Las categorías de precipitación son lluvia positiva o traza Ip, cero identificado y valor sin identificar. Acum y valores ausentes o inválidos se consideran sin identificar cuando falta evidencia de precipitación positiva. El panel AEMET horario utiliza su intensidad reconstruida y los ceros acordados por el equipo.

El recuento solar es independiente y se desglosa en valor positivo, cero y sin identificar. Usa radiación solar municipal e insolación diaria AEMET. La insolación diaria repetida en un panel horario o en accidentes describe el día de contexto. Las categorías de lluvia y sol pueden coincidir. Los datos originales municipales tienen una granularidad diferente y su clasificación meteorológica aparece como «No aplica». Los datasets preparados comparten datos de origen y sus filas no deben sumarse como observaciones independientes.

## Dashboard local — etapa 1

Desde la raíz, instala las dependencias en el entorno virtual y prepara el resumen:

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/backend/dashboard_data.py
.venv/bin/python src/frontend/dashboard.py
```

Abre `http://127.0.0.1:8050`. Para otro puerto: `.venv/bin/python src/frontend/dashboard.py --puerto 8051`.

La pantalla permite filtrar fechas inclusivas y distritos y agrupar por semana (lunes a domingo), mes o año. Muestra accidentes registrados, franjas distrito-hora, porcentaje de franjas con accidentes y cobertura de al menos una variable meteorológica. Vaciar distritos o invertir fechas muestra una selección sin datos. Los periodos extremos pueden estar incompletos.

El resumen `data/processed/dashboard/resumen_diario.csv` se genera desde el panel 02.1 y conserva el calendario Europe/Madrid, incluidos días de 23 y 25 horas. Se validan claves distrito + instante antes de agregar. No contiene expedientes ni registros personales. Dash lee únicamente el agregado una vez al arrancar: si cambia el panel, vuelve a generar el resumen y reinicia la aplicación. La preparación retiene las claves para comprobar unicidad; su memoria crece con el panel.

Validación del 3 de diciembre de 2026: 1.411.179 franjas, 151.712 accidentes, 138.954 positivas, 1.272.225 negativas, 918.640 franjas con alguna medición y 492.539 sin ninguna. El CSV consolidado de accidentes y el panel son universos distintos; los indicadores de esta pantalla proceden exclusivamente del panel.

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard test_eda_datasets
```

Pasaron las nueve pruebas de esta selección, incluida una llamada HTTP real al callback de Dash mediante el cliente de pruebas. No se repitió la suite Spark completa. La revisión visual en navegador queda pendiente. Esta entrega no incluye mapas, calidad de estaciones, inferencia ni streaming.

**Apariencia del dashboard.** El selector «Apariencia» permite alternar entre oscuro (inicial) y claro; la elección se guarda localmente en el navegador. El tema afecta también al gráfico y a los controles, sin cambiar los datos ni los filtros. Tras actualizar el código, reinicia `src/frontend/dashboard.py` y recarga la página para ver el selector.

## Dashboard local — etapa 2: mapas

Prepara la consulta horaria una vez y reinicia Dash:

```bash
.venv/bin/python src/backend/dashboard_geography.py
.venv/bin/python src/frontend/dashboard.py
```

La aplicación sigue en `http://127.0.0.1:8050`. Si partes de cero, ejecuta también `src/backend/dashboard_data.py` antes de abrirla. La preparación crea `data/processed/dashboard/mapas.sqlite`, un resultado reproducible que se regenera al ejecutar el comando. No modifica el panel original. Después de cambiar el panel, vuelve a preparar ambos resultados.

El mapa de concentración utiliza el periodo y los distritos de arriba, más sus propios filtros de días de semana y rango inclusivo de horas locales. Muestra recuentos, no tasas de riesgo. Los distritos fuera de selección quedan sin colorear; cero accidentes es una observación distinta de ausencia de selección. La escala azul/violeta se adapta a cada selección.

El mapa de acumulación tiene su propio selector de fecha y muestra el día completo en los 21 distritos, independientemente de los filtros del primer mapa. Incluye deslizador horario y botones propios de Dash: Reproducir, Pausa y Reiniciar. El estado muestra la fecha, la hora, el paso y los accidentes de la hora y acumulados. Al cambiar de fecha vuelve al inicio en pausa; al terminar se detiene automáticamente. Los recuentos del día se consultan una sola vez y cada paso conserva el zoom del mapa. Comienza en cero y cada paso incorpora los accidentes de la hora indicada. El tooltip muestra accidentes de esa hora y acumulado. La escala naranja/roja es fija para todo el día, pero puede cambiar entre fechas. Las horas repetidas incluyen su offset UTC. Se rechazan días incompletos sin imputar sus casillas como cero.

La cartografía oficial se lee de `data/aemet/01-estaciones/distritos_wgs84.geojson`; los códigos oficiales enlazan con `config/districts.json`. No se usan teselas externas. Los mapas respetan la apariencia claro/oscuro. Esta etapa usa históricos del panel; la integración con las salidas de Structured Streaming sigue pendiente.

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard test_dashboard_maps
```

Validación del 3 de diciembre de 2026: ocho pruebas aprobadas, base local con 1.411.179 casillas y 151.712 accidentes. Acumulaciones reales: 30/03/2025, 23 horas y 53 accidentes; 26/10/2025, 25 horas y 73 accidentes; 15/03/2026, 24 horas y 46 accidentes. El callback del mapa diario responde HTTP 200. La inspección visual y la reproducción en navegador quedan pendientes de revisión local con el equipo.

**Comprobar la actualización geográfica.** Sobre el mapa de concentración aparece el total de accidentes, distritos, periodo y horas de la selección, junto con un indicador de carga al consultar. La escala se recalcula por selección: colores similares pueden representar recuentos diferentes. En 2025, Centro y Retiro suman 2.309 accidentes con todos los días y horas; limitando a lunes de 00:00 a 06:00, suman 21. Esta comprobación pasó por el callback HTTP y se añadió una prueba sintética de cambio de filtro. Las nueve pruebas de dashboard/mapas pasan. Si el navegador no refleja esos cambios, queda por identificar si falla el filtrado, la reproducción o el dibujo inicial; la respuesta del servidor por sí sola no verifica el renderizado del navegador.

## Arquitectura: data, backend y frontend

La reorganización separa físicamente los scripts sin cambiar las rutas de fuentes, paneles, modelos, checkpoints ni informes:

| Parte | Ubicación | Responsabilidad |
|---|---|---|
| Data | `data/` y catálogos de `config/` | Fuentes originales, cartografía y productos preparados. |
| Backend | `src/backend/` | Scripts 01–05, transformaciones, EDA, entrenamiento, evaluación, streaming, preparación de resúmenes y consultas SQL. |
| Frontend | `src/frontend/` | Aplicación Dash, filtros, callbacks de presentación, figuras, mapas y CSS en `assets/`. |

Los módulos del backend conservan sus nombres e imports internos. `script_modules.py` continúa junto a los scripts numerados que carga. Las rutas calculadas a partir de `__file__` apuntan a la raíz del proyecto desde la nueva profundidad. Dash sigue siendo una sola aplicación; sus callbacks consultan funciones del backend sin una API adicional.

Para abrir la interfaz desde la raíz:

```bash
.venv/bin/python src/frontend/dashboard.py
```

Para preparar sus datos, si hace falta regenerarlos:

```bash
.venv/bin/python src/backend/dashboard_data.py
.venv/bin/python src/backend/dashboard_geography.py
```

Para ejecutar las pruebas con ambas carpetas disponibles para importar:

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest discover -s tests
```

Las pruebas de Spark requieren Java 11 y permisos para abrir sockets locales. El documento `src/memoria.md` conserva su ubicación; no forma parte del código reorganizado. La bitácora conserva rutas históricas de decisiones anteriores; esta sección y los comandos de la guía utilizan las rutas vigentes.

**Validación de la separación (3 de diciembre de 2026):** 66 pruebas aprobadas en la suite completa con PySpark 3.5.7 y Java 11, 24 entradas verificadas con `--help` y respuestas HTTP 200 para página, layout y CSS. La suite Spark se ejecutó fuera del aislamiento por sus sockets locales. No se repitieron entrenamientos sobre datos reales. Revisión visual en navegador pendiente.

**Continuación de etapa 2 — controles de reproducción.** La aplicación ya no depende de fotogramas animados de Plotly para avanzar el mapa diario: un reloj de Dash actualiza la hora seleccionada. Reproducir continúa desde el paso actual (o desde cero si terminó), Pausa conserva la hora y Reiniciar vuelve a cero en pausa. El deslizador permite inspeccionar cualquier hora. La lectura ausente o un día incompleto muestran un mensaje y no activan el reloj. Se mantienen los marcos individuales y ambos temas.

Validación de esta continuación: 16 pruebas de dashboard, mapas y EDA aprobadas, incluida la secuencia de carga, reproducción, pausa, reinicio, parada final, cambio de fecha y actualización del mapa mediante HTTP. Los días reales de 23, 25 y 24 horas conservan sus totales de 53, 73 y 46 accidentes respectivamente. No fue necesario regenerar la base de mapas ni reentrenar modelos. La revisión visual en navegador y la conexión al streaming siguen pendientes.

**Arranque directo del dashboard.** La entrada `src/frontend/dashboard.py` localiza el backend mediante su propia ruta, sin configurar `PYTHONPATH`. Desde la raíz ejecuta `.venv/bin/python src/frontend/dashboard.py`. En PyCharm, elige ese archivo como script y el intérprete `.venv/bin/python` del proyecto. La ubicación de trabajo no afecta a las rutas de datos. Para otro puerto añade `--puerto 8051`. Si falta Dash, instala las dependencias con `.venv/bin/python -m pip install -r requirements.txt`.

La corrección se verificó arrancando un servidor real desde `/tmp`, sin `PYTHONPATH`: página, layout y CSS respondieron HTTP 200 y la consulta diaria de 15/03/2026 devolvió 24 horas y 46 accidentes. El servidor temporal se cerró tras la comprobación.

## Dashboard local — etapa 3: meteorología y calidad

Los agregados de esta entrega ya están preparados en la copia local. Para abrirla:

```bash
.venv/bin/python src/frontend/dashboard.py
```

Para regenerar únicamente los nuevos agregados:

```bash
.venv/bin/python src/backend/dashboard_weather.py
```

Este comando lee los meteorológicos originales y el panel horario existente, conserva ambos y genera `data/processed/dashboard/calidad_estaciones.csv` y `lluvia_diaria.csv`. No entrena modelos ni inicia Spark. Reinicia Dash después de regenerarlos. Si faltan los agregados, la aplicación muestra el comando pendiente en la sección meteorológica.

La vista de calidad utiliza los filtros superiores de periodo y distrito y un selector de magnitud para el mapa, el ranking y la tabla de porcentajes. La gráfica de disponibilidad muestra barras por estación para una magnitud elegida con su propio selector. Su filtro de estaciones permite comparar una o varias; las opciones se ajustan a los distritos superiores. Estos filtros son independientes de la magnitud del mapa y del ranking. El mapa y la disponibilidad utilizan las 21 estaciones municipales iniciales declaradas en `config/dashboard_stations.json`, junto con los límites distritales oficiales y sin teselas externas. Los puntos grises del mapa y las estaciones indicadas como «sin registros» en disponibilidad significan que no hay publicaciones evaluables para esa estación y magnitud en la selección, no un 0 % de validez. Los distritos sin estación propia no reciben calidad imputada de otra zona.

La unidad es la casilla publicada H01–H24 en una fila original de estación, magnitud y fecha de origen. Se conserva esa fecha de origen: H24 puede corresponder al día civil siguiente y no se equipara a una hora física de accidente. El denominador no inventa mediciones para meses sin archivo ni variables no publicadas. Las filas repetidas de las fuentes cuentan como publicaciones, no como observaciones únicas. No se presupone que una magnitud corresponda a un sensor físico independiente.

Los estados son exclusivos y siguen este orden: ausencia de valor; no finito; texto no numérico; fuera del rango existente del modelo; bandera distinta de V; válido. Para temperatura se usa −40 a 60 °C, precipitación 0 a 300 mm, humedad 0 a 100 % y viento 0 a 100 m/s. Las otras tres magnitudes solo requieren valor finito y bandera V: no se han añadido límites de plausibilidad nuevos. Una bandera V no garantiza por sí sola plausibilidad física. La tabla desglosa porcentajes de todos los estados y el ranking muestra la proporción con incidencias entre casillas publicadas, no un recuento de sensores defectuosos.

La comparación con accidentes procede exclusivamente del panel completo, usa el calendario Europe/Madrid y muestra accidentes, franjas, franjas positivas y porcentaje positivo para lluvia mayor que cero, cero observado, sin medición y valor inválido. El cuarto grupo conserva negativos o valores superiores a 300 mm sin mezclarlos con cero ni con ausencia. Un grupo sin casillas muestra proporción no estimable. La meteorología es observada durante la misma hora: el gráfico describe asociación y no causalidad ni predicción anticipada. Las variables del accidente no generan meteorología.

Verificación real del 3 de diciembre de 2026: 238.039 agregados diarios de calidad en las siete magnitudes del panel; 5.712.936 casillas publicadas, de las que 5.617.570 cumplen la regla de validez, 1.331 quedan fuera de los límites existentes y 94.035 son rechazadas por bandera. No hay ausentes, textos no numéricos ni no finitos en esas casillas originales; esto no implica cobertura completa del calendario. La magnitud 80 aporta otras 420 filas originales y está fuera de esta vista.

| Grupo de precipitación | Franjas | Accidentes | Franjas con accidentes |
|---|---:|---:|---:|
| 0 mm | 471.111 | 42.585 | 39.466 |
| Más de 0 mm | 25.265 | 3.158 | 2.824 |
| Sin medición | 914.803 | 105.969 | 96.664 |

No se encontraron negativos ni valores superiores a 300 mm en el panel de esta ejecución. Los grupos suman 1.411.179 franjas, 151.712 accidentes y 138.954 positivas.

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard_weather test_dashboard test_dashboard_maps test_eda_datasets
```

Las 21 pruebas pasan, incluidos ceros frente a ausencias, estados exclusivos, casillas inválidas, estaciones no evaluables, conservación de denominadores y callbacks HTTP sintéticos. Los callbacks nuevos también responden HTTP 200 con los agregados reales. La comprobación visual en navegador queda pendiente. No se repite la suite Spark porque no se altera su pipeline.

**Disponibilidad con filtros.** A petición del equipo, la matriz conjunta se sustituye por barras horizontales para una sola magnitud. Cambiar la magnitud o las estaciones actualiza únicamente esa gráfica; periodo, distritos y apariencia siguen aplicándose desde arriba. Al vaciar estaciones se muestra una selección sin datos. Si cambian los distritos se conservan las estaciones compatibles; si ninguna anterior pertenece a la nueva selección se ofrecen las del nuevo distrito. El porcentaje sigue usando las casillas publicadas y el tooltip muestra el denominador. No hay que regenerar agregados. Se verifica por HTTP que cambiar de magnitud cambia la serie y que quitar estaciones elimina sus barras.

## Informe de avance del dashboard en LaTeX

El informe se guarda en `reports/avance_dashboard/informe_avance_dashboard.tex` y su PDF en la misma carpeta. Usa la plantilla académica facilitada por el autor y el escudo extraído de la portada de la propuesta original. Contrasta las seis secciones de la propuesta de 19 de noviembre de 2026 con el estado verificado del 3 de diciembre: la evolución temporal de incidencias, la predicción interactiva y la monitorización conectada a streaming siguen pendientes.

Para recompilar con una distribución LaTeX disponible en el equipo, ejecuta desde `reports/avance_dashboard/`:

```bash
pdflatex informe_avance_dashboard.tex
pdflatex informe_avance_dashboard.tex
```

También puede compilarse con `tectonic informe_avance_dashboard.tex`. Hay que conservar `escudo_universidad.png` junto al fuente. La compilación de esta entrega usa Tectonic temporal en `/tmp`, sin añadir dependencias al entorno Python del proyecto. El informe conserva el profesor indicado en la plantilla del usuario; la referencia a la propuesta identifica por separado el documento original.

**Formato final del informe:** por petición del autor, el informe se reduce a dos páginas, sin índice ni desarrollo técnico. Resume funcionalidades disponibles, pendientes y ajustes realizados respecto a la propuesta.

**Selección de estaciones del dashboard:** las vistas de calidad se limitan a las primeras 21 filas del catálogo municipal original mediante una lista explícita de códigos en `config/dashboard_stations.json` (hasta el código 110). Se excluyen de la interfaz los códigos 111–115. Los originales y agregados completos se conservan; no hace falta regenerarlos. Reinicia Dash y recarga el navegador para actualizar el selector de estaciones. Los filtros de distrito pueden reducir aún más las estaciones disponibles.

## Navegación del dashboard por pestañas

La interfaz se organiza en **Resumen**, **Mapa por distrito**, **Acumulación diaria**, **Calidad meteorológica** y **Accidentes y lluvia**. En calidad, las subpestañas permiten elegir **Mapa de estaciones**, **Disponibilidad** o **Incidencias**. El bloque **Filtros generales** despliega periodo, distritos y agrupación temporal; los selectores conservan sus valores al cambiar de temática. La agrupación afecta a la evolución temporal del resumen. Las tablas detalladas y los criterios de lectura se despliegan cuando se necesitan. Los modos claro y oscuro siguen siendo globales. La pestaña principal elegida se recuerda durante la sesión del navegador. Los gráficos solicitan reajuste de tamaño al mostrarse.

Esta organización no cambia datos, resultados ni las 21 estaciones seleccionadas y no requiere regenerar agregados. Si la aplicación está abierta, hay que reiniciarla y recargar la página para cargar la navegación nueva.


## Evolución temporal de incidencias meteorológicas

En **Calidad meteorológica → Incidencias**, la gráfica temporal permite elegir semana, mes o año. Utiliza el periodo y los distritos de los filtros generales y la magnitud del mapa y del ranking. Conserva las 21 estaciones configuradas para el dashboard.

Cada serie representa un estado exclusivo: ausente, no finito, no numérico, anómalo o rechazado por bandera. El porcentaje se calcula sumando las casillas del estado y dividiendo entre todas las casillas publicadas del periodo seleccionado; no se promedian porcentajes de estaciones. El tooltip muestra ambos recuentos. Los periodos intermedios sin publicaciones cortan las líneas; los extremos pueden ser parciales. Se conserva la fecha de origen H01–H24, sin reinterpretarla como instantes de cambio de hora.

No hace falta regenerar agregados. Reinicia con `.venv/bin/python src/frontend/dashboard.py`, recarga la página y abre la pestaña Incidencias. Validación reproducible:

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard_weather test_dashboard test_dashboard_maps test_eda_datasets
```

Resultado: 26 pruebas aprobadas, incluidas ponderación por publicaciones, huecos, filtros vacíos y callback HTTP de la nueva gráfica. La revisión visual en navegador queda pendiente.


## Filtros y fuentes según la vista activa

Las pestañas aparecen antes de «Filtros de la vista». Periodo y distritos se muestran en Resumen, Mapa por distrito, Calidad meteorológica y Accidentes y lluvia, donde sí afectan a los resultados. La agrupación semanal/mensual/anual de ese bloque solo aparece en Resumen. En Acumulación diaria se oculta el bloque compartido: usa el día y el control horario propios, sobre los 21 distritos. Las selecciones se conservan al cambiar de pestaña.

El estado de selección del resumen permanece dentro de Resumen. Las notas «Fuentes y criterios de esta vista» pertenecen a la pestaña visible: panel y resumen diario, recuentos geográficos, reproducción histórica o comparación por precipitación. Calidad meteorológica tiene notas específicas para Mapa de estaciones, Disponibilidad e Incidencias, sobre publicaciones H01–H24, sin utilizar denominadores de accidentes. El selector compartido de magnitud cambia su etiqueta entre mapa e incidencias; Disponibilidad mantiene su selector propio.

Para ver los cambios, reinicia `.venv/bin/python src/frontend/dashboard.py` y recarga el navegador. No hace falta regenerar datos. Validación: 28 pruebas aprobadas de dashboard, mapas, meteorología y EDA, incluidas las respuestas HTTP de visibilidad por pestaña. Revisión visual en navegador pendiente.


## Adaptación del dashboard al tamaño disponible

El dashboard permite que filtros, indicadores y pestañas se distribuyan en varias filas; tablas extensas tienen desplazamiento dentro de su contenedor. Los mapas y series usan alturas adaptadas a la ventana. La disponibilidad aumenta su altura con el número de estaciones seleccionado para mantener las etiquetas legibles.

El recurso `src/frontend/assets/dashboard_resize.js` observa el tamaño de los contenedores de Plotly y solicita su reajuste al cambiar ventana, pestaña o controles. Agrupa las solicitudes por fotograma y evita redibujar contenedores ocultos o sin cambios de tamaño. No requiere dependencias nuevas.

Reinicia `.venv/bin/python src/frontend/dashboard.py` y recarga la página para cargar CSS y JavaScript nuevos. La validación automática cubre los callbacks y la sintaxis JavaScript; la comprobación visual en varios tamaños y con distintas cantidades de datos sigue pendiente.


**Corrección de gráficos al cambiar filtros (4 de diciembre).** La altura CSS de los gráficos prevalece sobre `height:100%` en línea, que podía colapsar el contenedor de Loading. El reajuste también se ejecuta tras redibujar los datos, para sincronizar el lienzo del mapa con su tarjeta. La disponibilidad comunica su altura mediante `--graph-height`. Reinicia Dash y recarga con Ctrl + Shift + R para actualizar ambos recursos. La regresión de tamaño puede comprobarse sin dependencias nuevas con `node tests/test_dashboard_resize.cjs`; complementa las pruebas Python del dashboard.


## Colores y ausencia de datos en mapas

Cada cambio de valores en los mapas de distrito, acumulación o estaciones cambia la identidad de la capa y su revisión de datos para renovar el dibujo; la cámara se conserva por separado. El mapa por distrito ajusta la escala a cada selección: si solo queda un distrito, su máximo puede seguir teniendo el mismo color aunque cambie el recuento. La acumulación conserva una escala fija dentro del día para mostrar el avance.

En calidad, una selección sin estaciones o sin publicaciones de la magnitud muestra una figura vacía con «Sin datos meteorológicos para esta selección». Con publicaciones en alguna estación, las demás estaciones seleccionadas sin registros siguen en gris. El ranking queda vacío si no hay datos. La tabla incluye el distrito de cada estación.

«Incidencias» significa casillas meteorológicas no válidas, no accidentes: ausencia, valor no finito, texto no numérico, valor fuera de límites o bandera distinta de V. Se cuenta cada casilla una sola vez, en ese orden. Porcentaje = 100 × casillas no válidas / casillas publicadas. El desplegable explicativo de Calidad detalla las categorías, límites y un ejemplo. No se diagnostican averías ni se añaden meses ausentes al denominador.

En la configuración actual Juan Carlos I pertenece a Barajas (código 59). Las estaciones de Arganzuela (114 y 115) quedan fuera de las 21 estaciones iniciales acordadas para el dashboard; por ello ese distrito no tiene estaciones en esta vista. No implica ausencia de meteorología en todas las fuentes del proyecto.


**Mapas con vista fija.** Mapa por distrito, Acumulación diaria y Mapa de estaciones muestran Madrid completo y adaptan el encuadre al contenedor. No permiten zoom ni desplazamiento manual y no muestran barra de herramientas. Mantienen los tooltips, filtros y controles de reproducción. Reinicia Dash y recarga con Ctrl + Shift + R para aplicar los recursos actualizados.


**Mapa blanco sin selección.** Madrid conserva una base blanca con contornos. Solo los distritos seleccionados con accidentes en los datos filtrados reciben intensidad de color; cero accidentes permanece blanco. Sin selección o sin recuentos positivos, la escala se oculta. El lienzo se sustituye al cambiar los recuentos para retirar rellenos de filtros anteriores. La misma regla se aplica al avance y reinicio de acumulación diaria.


**Actualización del relleno en reproducción.** Cada paso publica el color explícito de cada distrito, calculado con su acumulado y el máximo fijo del día. La traza conserva los tooltips y la escala; las capas geográficas muestran el relleno actual. Reiniciar devuelve todos los distritos a blanco. Es necesario reiniciar el proceso Python que sirve el dashboard y después recargar la página; actualizar solo el navegador no carga los cambios del servidor.


**Actualización del mapa de estaciones.** El mapa renueva su contenedor al cambiar los datos para retirar puntos o tooltips de una selección anterior. Cada tooltip indica la magnitud representada. Para comparar con Disponibilidad, elige la misma magnitud en sus dos selectores independientes y mantén el mismo periodo y distritos. El Pardo tiene un 99,33 % válido de temperatura sobre el periodo completo local. Este cambio requiere reiniciar Dash y recargar la página; no requiere regenerar agregados.


**Tamaño estable al actualizar mapas.** Los mapas conservan la altura de su contenedor y el encuadre inicial al filtrar o reproducir; la recreación del lienzo ya no recalcula su zoom. La adaptación queda reservada a cambios reales de tamaño de ventana. Reinicia Dash y recarga con Ctrl + Shift + R para aplicar los recursos actualizados.


**Altura y área de dibujo constantes.** El propio gráfico tiene altura explícita, igual a la del contenedor permanente. Los mapas reservan un margen constante para la escala de color, evitando que su aparición reduzca el área geográfica. Estos ajustes sustituyen la altura porcentual de la corrección anterior. No afectan a los recuentos ni al relleno de distritos.


**Mapas distritales del mismo tamaño.** Mapa por distrito y Acumulación diaria comparten un área ampliada y el mismo encuadre para un tamaño de ventana dado. La reproducción conserva su lienzo y actualiza las capas de color sin recrearlo en cada hora. El encuadre se restaura también tras actualizaciones de datos que no modifican el tamaño del contenedor. Reinicia Dash y recarga con Ctrl + Shift + R para aplicar ambos cambios.


**Corrección de reproducción:** Acumulación diaria vuelve a renovar el lienzo cuando cambian sus acumulados, retirando la excepción de clave fija. La altura ampliada y la cámara compartida se mantienen; el mapa por distrito no cambia. Reinicia Dash y recarga para aplicar el ajuste del servidor.


## Dashboard local — Predicción interactiva

Reinicia `.venv/bin/python src/frontend/dashboard.py` y abre **Predicción**. Elige distrito, fecha y hora locales e introduce temperatura, precipitación, humedad relativa y viento. Pulsa **Calcular probabilidades**. Los filtros generales se ocultan porque esta pestaña tiene sus propios controles. Las vistas y mapas existentes se conservan.

Se muestran la probabilidad de al menos un accidente de la regresión logística de calendario (03.1), la de calendario y meteorología (04.1) y la diferencia en puntos porcentuales. Cada resultado identifica la fecha, hora y variables realmente consultadas; si cambias entradas, vuelve a pulsar el botón. El resultado corresponde a un escenario introducido por el usuario, no a una descarga meteorológica ni a una predicción anticipada. Las mediciones meteorológicas representan la misma hora, por lo que la comparación es retrospectiva y no causal.

Se reutilizan `data/processed/train/ayuntamiento/03.1-ayuntamiento_lr_calendario/modelo` y `04.1-modelo_meteorologico/modelo`, entrenados en 2019–2024 y evaluados en 2025. No se modifica ningún modelo ni se emplean datos de 2026 para ajustar transformaciones. No se trata de la referencia de frecuencias históricas ni de los modelos de recuento: esta primera versión compara las dos regresiones logísticas equivalentes.

Una magnitud vacía conserva ausencia y el pipeline meteorológico la imputa con la media aprendida en entrenamiento; precipitación cero conserva el cero observado. Se reutilizan los límites del modelo y se rechazan entradas no finitas o fuera de esos límites. Calendario Europe/Madrid, lunes=1: la vista rechaza las horas inexistentes de primavera y las repetidas de otoño en lugar de elegir una ocurrencia silenciosamente.

Spark y los modelos se cargan una sola vez, al realizar la primera consulta, que puede tardar más. No se inicia Spark al abrir las otras pestañas ni se entrena en callbacks. Las consultas se serializan dentro de la instancia local. Si necesitas configurar Java, antes de arrancar Dash ejecuta:

```bash
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64
export SPARK_LOCAL_IP=127.0.0.1
unset SPARK_HOME
.venv/bin/python src/frontend/dashboard.py
```

Consulta reproducible sin navegador:

```bash
.venv/bin/python src/backend/dashboard_prediction.py --distrito 1 --fecha 2026-03-15 --hora 12 --temperatura 15 --precipitacion 0 --humedad_relativa 60 --velocidad_viento 2
```

Resultado comprobado con los modelos locales: calendario **11,8362 %**, meteorología **10,8598 %**, diferencia **−0,9764 puntos porcentuales**. Es una consulta de escenario, no una evaluación final de 2026.

Validación acotada:

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard_prediction test_dashboard
```

Doce pruebas aprobadas; consulta real de inferencia aprobada. La prueba HTTP del formulario usa un predictor simulado y se complementa con la consulta real anterior. No se ejecutó toda la batería ni se comprobó visualmente la nueva pestaña. Siguiente etapa: monitor conectado a las salidas de Structured Streaming y modo streaming de Acumulación diaria.


## Relacionar predicción y acumulación diaria

Después de **Calcular probabilidades**, la pestaña Predicción muestra «Predicción basada en datos de calendario» y «Probabilidad basada en datos meteorológicos». Si existe el agregado histórico de ese distrito y esa hora, aparece **¿Coincidió con lo que ocurrió?**, con los accidentes registrados, la decisión de cada modelo y su coincidencia con el registro.

La decisión usa `probabilidad > umbral`, con los umbrales ya guardados en las métricas de 03.1 y 04.1. No se usa un 50 % arbitrario ni se ajusta el umbral al resultado. Se compara contra `accidentes de esa hora > 0`, nunca contra el acumulado diario. Una probabilidad expresa incertidumbre: el acierto/fallo corresponde a esa decisión binaria y un caso no resume la precisión global.

El botón **Ver este día en Acumulación diaria** abre la vista existente en la fecha calculada e indica distrito y hora objetivo. Usa los controles de reproducción hasta esa hora para verla incluida en el acumulado. El botón enlaza el escenario que realmente se calculó, aunque después se editen los campos del formulario. Las dimensiones, colores y controles del mapa se conservan.

Si la consulta no tiene filas históricas disponibles, no se interpreta como cero accidentes: la comparación queda sin evaluar y el enlace se desactiva. Un cero publicado sí permite evaluar. Las comprobaciones de 2019–2024 se identifican como periodo de entrenamiento; 2025, validación; 2026, evaluación final puntual. La comparación meteorológica sigue usando el escenario introducido por el usuario, que puede diferir del clima real, y no demuestra predicción anticipada.

No hace falta regenerar datos ni entrenar. Reinicia Dash y recarga. Verificación acotada: seis pruebas de predicción aprobadas, incluidas hora objetivo frente a acumulado previo, cero frente a ausencia, umbral estricto y enlace al escenario calculado. Sin nueva sesión de Spark ni revisión visual en navegador.


## Histórico de predicciones dentro de Acumulación diaria

Bajo el mapa aparece **Predicciones publicadas de este día** únicamente si hay predicciones diarias calculadas para la fecha seleccionada. No hay un selector de ejecuciones, modelos en memoria ni resultados externos. Tampoco hay un segundo mapa ni un temporizador adicional.

La tabla acumula los distritos y las horas ya reproducidas: distrito, hora con offset, probabilidad, decisión, accidentes de esa hora y coincidencia con lo registrado. Pausar o retroceder el deslizador conserva las filas anteriores, para revisar dónde falló. **Reiniciar** vuelve al inicio del contraste visible sin borrar las predicciones calculadas; al reproducir de nuevo reaparecen sus filas. Una observación ausente queda sin evaluar, no se convierte en cero ni en fallo.

Las predicciones se conservan por fecha en el almacenamiento de la sesión del navegador. Consultar más distritos añade sus casillas; recalcular una misma clave distrito-hora la actualiza sin duplicarla. Cambiar a otra fecha recupera su histórico si ya se había calculado. No se crea un archivo permanente de predicciones ni se sobrescriben los resultados originales.

La reproducción reutiliza las probabilidades guardadas y no vuelve a inferir ni a leer publicaciones de otros modelos. El mapa mantiene su fuente histórica, colores, dimensiones y controles. Los scripts y artefactos de Structured Streaming siguen disponibles en el repositorio, pero esta tabla muestra exclusivamente las predicciones generadas desde Predicción.

## Predecir un día completo

En **Predicción**, elige la fecha y selecciona uno o varios códigos en **Distritos del día completo**. Pulsa **Predecir día completo**. El selector superior de un solo distrito sigue siendo exclusivo de la consulta de una hora. No necesitas elegir una hora ni rellenar las cuatro magnitudes manuales para este botón. Se muestra una curva de probabilidades por hora, la tabla completa de decisiones y, donde exista registro, accidentes y coincidencias con lo observado.

Por defecto solo se ejecuta la regresión de calendario: no lee meteorología de las horas futuras. La opción **Comparar también con meteorología histórica de cada hora** añade la regresión meteorológica usando las mediciones del panel horario guardado, no repitiendo el clima del formulario durante todo el día. Esa comparación es retrospectiva. Si no existen filas meteorológicas para el día, pide usar solo calendario; las magnitudes ausentes o inválidas dentro de un día disponible se imputan con las medias del pipeline entrenado y se identifican en la tabla. El cero observado se conserva.

Europe/Madrid genera 23, 24 o 25 horas físicas. Las horas repetidas llevan su offset UTC. El resultado representa probabilidades horarias: no se suman ni se multiplican para inventar una probabilidad conjunta del día. Los umbrales permanecen fijados en los artefactos de entrenamiento. Sin observación histórica, la hora queda sin evaluar, no se interpreta como cero. Los resultados se identifican como entrenamiento 2019–2024, validación 2025 o evaluación final puntual 2026.

Pulsa **Ver este día en Acumulación diaria**. La tabla bajo el mapa acumula las predicciones de los distritos elegidos hasta la hora más avanzada reproducida, sin borrar las anteriores al retroceder. Se eliminó el selector de ejecuciones y solo aparece el bloque si hay predicciones para ese día. Cambiar de hora no vuelve a inferir ni lanza Spark; utiliza el resultado ya calculado. El mapa mantiene sus datos históricos y su aspecto. Si cambias a otra fecha, muestra únicamente el histórico que corresponda a esa fecha, si existe.

La consulta **Calcular probabilidades de una hora** sigue funcionando con sus entradas manuales y validación de horas ambiguas. Ambas modalidades comparten los mismos modelos y sesión. El día se procesa en un lote por modelo, sin 24 arranques independientes ni entrenamiento nuevo.

Consulta reproducible desde la raíz, con el entorno Java/Spark ya configurado:

```bash
.venv/bin/python src/backend/dashboard_day_prediction.py --distrito 1 2 --fecha 2026-03-15
```

Añade `--meteorologia-historica` para la comparación retrospectiva. La consulta real de calendario produjo 24 probabilidades en Centro para esa fecha; a las 12:00 devuelve 0,1183624352, coincidente con la consulta individual comprobada. No se repitió una ejecución real con meteorología histórica ni una revisión visual de la interfaz.

Pruebas acotadas:

```bash
PYTHONPATH=src/backend:src/frontend:tests .venv/bin/python -m unittest test_dashboard_day_prediction test_dashboard_prediction test_dashboard
```

Veintiuna pruebas aprobadas, incluidas horas de cambio de horario, ausencia frente a cero, procesamiento en lote, botón diario independiente de los campos horarios y enlace a la misma hora del mapa. Reinicia Dash y recarga para ver el botón nuevo. No hace falta regenerar datos ni entrenar.


**Actualización de varios distritos e histórico.** El lote usa claves distrito + instante absoluto, para no mezclar probabilidades ni observaciones de lugares que comparten hora. Los días ordinarios producen 24 filas por distrito; los cambios de hora, 23 o 25. El límite de consulta es de 21 × 25 casillas, sin recoger el panel completo. La meteorología retrospectiva conserva la misma clave y distingue ceros de ausencias.

Verificación de esta actualización: 31 pruebas acotadas aprobadas, incluidas dos probabilidades distintas para dos distritos a la misma hora, selección vacía, fusión del histórico sin duplicados, retroceso sin pérdida de filas y cambio de fecha sin heredar la posición horaria anterior. Sin nueva inferencia real de Spark ni revisión visual. Reinicia Dash y recarga para ver los nuevos controles; el histórico comienza con las predicciones calculadas desde esta versión en la sesión.


## Comprobación reproducible y CI del dashboard

Comando único desde la raíz:

```bash
.venv/bin/python tests/run_dashboard_checks.py
```

Requiere las dependencias existentes de `requirements.txt` y Node.js. El ejecutor localiza `src/backend`, `src/frontend` y `tests` mediante su propia ruta, reúne ocho módulos de pruebas y ejecuta también `tests/test_dashboard_resize.cjs`. No abre navegador, no inicia una sesión Spark, no entrena y no necesita los artefactos de `data/processed`.

La cobertura incluye filtros, denominadores, mapas, controles horarios, calidad, predicción de una hora y varios distritos, histórico de sesión y publicaciones sintéticas. La nueva integración HTTP recorre el botón diario para dos distritos, el almacenamiento de 48 casillas, el enlace al mapa, las seis primeras filas históricas y su conservación al retroceder. Verifica además que el mapa mantenga el acumulado correcto. Su predictor es simulado: comprueba la conexión entre componentes, no sustituye la consulta real de modelos ni una revisión visual de Plotly.

**Resultado local:** 49 pruebas Python y la regresión JavaScript aprobadas. El mismo comando se ejecutó en una copia temporal que solo contenía código, pruebas, configuración y los dos archivos públicos necesarios: catálogo municipal de estaciones y cartografía distrital. No se copiaron paneles, métricas, modelos ni ejecuciones de streaming. También pasó en esa copia.

El workflow `.github/workflows/dashboard_checks.yml` está preparado para push, pull request y ejecución manual. Instala Python 3.10, Node.js 24 y las dependencias del proyecto; después usa exactamente el comando anterior. Las acciones de preparación siguen sus [documentaciones oficiales de Python](https://github.com/actions/setup-python) y [Node.js](https://github.com/actions/setup-node). Solo solicita lectura del repositorio y no descarga datos de accidentes ni usa credenciales de AEMET.

**Estado real de CI:** configurado en los archivos locales, todavía sin ejecución remota comprobada. Para que GitHub Actions lo ejecute, deben versionarse y subirse juntos el workflow, los módulos de dashboard de `src/backend` y `src/frontend`, las pruebas y `config/dashboard_stations.json`. La reorganización local de `src` ya existente también debe quedar incluida en ese envío. Este trabajo no ha creado commits ni realizado pushes. No hace falta reiniciar Dash por esta etapa, porque no se cambia su interfaz.


## Limpieza de restos del monitor retirado

Tras la autorización del equipo se eliminó `src/backend/dashboard_streaming.py`, que solo controlaba el antiguo monitor, junto con sus seis pruebas obsoletas. El histórico activo está ahora en `src/frontend/dashboard_history_views.py` y su prueba en `tests/test_dashboard_history.py`; sus imports y el ejecutor de CI están actualizados.

Se conservaron las pruebas de modelos y del Structured Streaming real (`test_replay`, `test_streaming_flow` y `test_poisson_streaming`), el productor 05, los paneles, todos los modelos y la demostración principal `data/processed/streaming/presentacion_poisson/`. Se retiraron la copia idéntica `presentacion_poisson_nueva/` y las dos ejecuciones repetidas de la carpeta `streaming/dashboard/`, además de cachés, el log LaTeX, el exportador `context.py` sin referencias y los marcadores vacíos aprobados. Los informes, imágenes y fuentes LaTeX se conservan; el log puede regenerarse al compilar.

El inventario y resultado están en `reports/limpieza/inventario_limpieza.json`. El comando sigue siendo `.venv/bin/python tests/run_dashboard_checks.py`: 49 pruebas Python y la regresión JavaScript aprobadas. Para evitar regenerar cachés durante una comprobación de limpieza puede ejecutarse `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/run_dashboard_checks.py`. Las cachés de Python pueden reaparecer de forma normal al arrancar la aplicación.

## Construir y consultar DuckDB

Desde la raíz, con el entorno virtual creado y las dos salidas municipales y el catálogo de estaciones disponibles, ejecutar:

```bash
.venv/bin/python -m pip install duckdb==1.5.6
.venv/bin/python src/build_database.py
```

El constructor importa el CSV integrado, el panel Parquet y el catálogo municipal. Valida el contenido antes de publicar `data/processed/madrid.duckdb`. Para regenerarla, ejecutar `.venv/bin/python src/build_database.py --overwrite` y reabrir las conexiones lectoras para consultar la nueva versión. El directorio generado ya está excluido de Git. DuckDB funciona dentro de Python y no requiere servidor ni credenciales.

Abrir las conexiones de consulta en solo lectura y fijar la zona de presentación de los instantes:

```bash
.venv/bin/python - <<'PY'
import duckdb
with duckdb.connect("data/processed/madrid.duckdb", read_only=True) as db:
    db.execute("SET TimeZone='Europe/Madrid'")
    print(db.sql("SHOW TABLES"))
    print(db.sql("DESCRIBE panel_distrito_hora"))
    print(db.sql("SELECT cod_distrito, count(*) FROM accidentes GROUP BY 1 ORDER BY 1"))
    print(db.sql("SELECT year(fecha_accidente), count(*) FROM accidentes GROUP BY 1 ORDER BY 1"))
    print(db.sql("""
        SELECT count(*), count(DISTINCT cod_distrito), countif(label=1), countif(label=0),
               countif(precipitacion>0), countif(precipitacion=0), countif(precipitacion IS NULL)
        FROM panel_distrito_hora
    """))
PY
```

Consulta los [recuentos verificados en los datos locales](dataset.md#base-sql-municipal) para contrastar la salida.

## Consultas SQL de referencia

Desde la raíz, ejecuta las seis consultas contra `data/processed/madrid.duckdb` en modo de solo lectura y repite la prueba con un panel sintético:

```bash
.venv/bin/python src/sql_reference.py
.venv/bin/python -m unittest discover -s tests -p 'test_sql_reference.py' -v
```

El script imprime las columnas y resultados por identificador (`SQL-01` a `SQL-06`). Vuelve a ejecutar el mismo comando para repetir las comprobaciones de coherencia entre consultas. Las preguntas, las sentencias y la interpretación de las salidas están en el [catálogo SQL](../knowledge/sql_examples.md).

## Índice documental local de Madrid

Desde la raíz, instala las dependencias en el entorno virtual y construye el índice en CPU:

```bash
.venv/bin/python -m pip install -r requirements.txt
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m src.build_rag_index
```

La primera construcción necesita acceso a Hugging Face para descargar la revisión fijada de `intfloat/multilingual-e5-base`. Las siguientes usan la caché en `data/processed/rag/model_cache/`. El índice FAISS `index.faiss` y `metadata.json` quedan en `data/processed/rag/`, que Git ignora. Las fuentes permanecen en `knowledge/`. El índice guarda solo embeddings de documentación y la recuperación usa el modelo local y los metadatos.

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m src.search_rag --pregunta '¿Cuántos accidentes hubo en Madrid durante 2025?'
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m src.search_rag --evaluar
```

La consulta muestra cinco coincidencias con su puntuación, encabezado y documento. La evaluación muestra la posición y similitud del ejemplo esperado para las seis preguntas y sus doce variaciones, además de las coincidencias para tres preguntas fuera de alcance. Las puntuaciones ordenan similitud textual y por sí solas no determinan si hay datos para responder. El Recall@5 mide un conjunto conocido porque las preguntas y variantes forman parte del catálogo indexado.

Repite el comando de construcción al cambiar algún documento de entrada. La búsqueda comprueba la huella de las fuentes y avisa si debe reconstruirse. En `SQL-06` se conserva el texto completo en los metadatos y se omite la tabla numérica del pasaje codificado para respetar el límite de tokens.

## Prototipo local de Text-to-SQL

Desde la raíz, comprueba que Ollama está escuchando y que el modelo figura en la lista. Instala SQLGlot si el entorno ya tiene las dependencias de RAG:

```bash
ollama list
.venv/bin/python -m pip install sqlglot==28.5.0
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m src.text_to_sql --pregunta '¿Cuántos accidentes hubo en Madrid durante 2025?'
```

Si `ollama list` indica que no hay servidor, inicia `ollama serve` en otra terminal y vuelve a comprobarlo. Se usa `127.0.0.1:11434` y `qwen2.5-coder:3b`. La solicitud se hace sin streaming, con temperatura 0, contexto de 8192 tokens, tope de 550 tokens generados y timeout de socket de 120 segundos. El cliente HTTP pertenece a la biblioteca estándar de Python.

El asistente utiliza FAISS y DuckDB locales. Admite las seis preguntas de referencia sobre totales, máximos por distrito y franja, evolución anual y cobertura y comparación por precipitación. Barrio, calle, multas y víctimas quedan fuera del esquema. El control de alcance cubre términos explícitos y el modelo puede también devolver `INSUFFICIENT_CONTEXT`. La salida JSON distingue el estado, los documentos recuperados y sus similitudes, el SQL de Ollama, el SQL validado, las columnas, los tipos y las filas de DuckDB.

SQLGlot analiza una sentencia completa, incluidas todas las expresiones. El subconjunto acepta un `SELECT` sobre una tabla autorizada con agrupaciones y funciones conocidas. Las CTE, subconsultas, uniones y accesos externos quedan fuera del subconjunto. DuckDB ejecuta en un proceso Linux separado con solo lectura, acceso externo y extensiones automáticas deshabilitados, un hilo, 128 MB de memoria configurada, sin volcado temporal y con un máximo de 100 filas de salida. El proceso tiene topes de 2 GiB de espacio de direcciones, 4 segundos de CPU como límite blando y 8 segundos de reloj antes de que el proceso padre lo termine. Una consulta válida puede seguir siendo semánticamente incorrecta.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_text_to_sql.py' -v
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m src.text_to_sql --evaluar > data/processed/rag/text_to_sql_evaluacion_4c.jsonl
```

La evaluación compara los campos identificados por su cálculo, las familias de tipos, el orden de filas y los valores. El informe separa los 27 casos originales de tres preguntas con otros periodos. Cada respuesta registra `llamadas_ollama` y, si hubo un reintento, `primer_intento` con el diagnóstico. El comando devuelve un código distinto de cero cuando algún caso falla.

## Asistente IA en Dash

Desde la raíz, con los agregados del dashboard ya preparados, comprueba los modelos locales y abre la aplicación existente:

```bash
ollama list
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python src/frontend/dashboard.py --puerto 8057
```

Abre `http://127.0.0.1:8057/`. Sin `--puerto`, Dash usa 8050. Si Ollama está detenido, inicia `ollama serve` en otra terminal. `ollama list` debe mostrar `qwen2.5-coder:3b`. La consulta usa el índice FAISS local y la base existente `data/processed/madrid.duckdb` en solo lectura.

Abre **Asistente IA**, escribe una pregunta o elige uno de los seis ejemplos y pulsa **Consultar**. La selección solo rellena el campo. El resultado muestra un valor o una tabla de DuckDB. **Detalles técnicos** incluye el SQL, el estado, los documentos recuperados y, cuando corresponda, el tiempo y el reintento.

Los ejemplos cubren totales de accidentes, máximo por distrito y por hora, evolución anual, cobertura de precipitación y comparación por categoría de precipitación. Barrio, calle, multas y víctimas quedan fuera de alcance. Las preguntas del asistente tienen sus propios periodos y distritos. Los filtros de las otras vistas se ocultan en esta pestaña.

La primera pregunta soportada carga el modelo de embeddings desde la caché local. El asistente revisa el índice al consultar y reutiliza el modelo en el mismo proceso. La petición es síncrona y el botón se deshabilita mientras está en curso. El tiempo mostrado en detalles corresponde a `responder()`, después de preparar los recursos locales. El asistente mantiene los límites y la validación del prototipo y puede rechazar consultas que no satisfagan el contrato.

Se comprobó el flujo en Chrome con Ollama y DuckDB locales. Para repetir la batería sintética de Dash y la regresión JavaScript:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/run_dashboard_checks.py
```

## Fuente común de Dash y del asistente

El arranque normal de Dash consulta `data/processed/madrid.duckdb` en modo de solo lectura. Resumen, mapas, acumulación, lluvia y observaciones de contraste usan `panel_distrito_hora`. Los indicadores se vuelven a consultar al cambiar los filtros y no requieren regenerar SQLite ni los CSV de resumen. Recarga la página si la actualización añade fechas o distritos al selector. El argumento `--resumen` se conserva para comprobaciones con CSV.

La calidad de estaciones usa `calidad_estaciones` y el catálogo usa `estaciones`. Para actualizar la calidad cuando cambian las publicaciones, genera el agregado con el preparador meteorológico y publícalo de forma separada en DuckDB:

```bash
.venv/bin/python src/backend/dashboard_weather.py
.venv/bin/python src/build_database.py --actualizar-calidad
.venv/bin/python src/frontend/dashboard.py
```

Si cambian los CSV o Parquet procesados que alimentan las tres tablas analíticas, vuelve a construir la base con `.venv/bin/python src/build_database.py --overwrite`. DuckDB es una copia materializada de esas fuentes. Detén los procesos lectores antes de actualizar la base y abre Dash nuevamente si la tabla de calidad se añadió por primera vez.

Resumen cuenta accidentes asignados a un distrito y una hora. Una pregunta del asistente sobre el total municipal puede incluir accidentes sin distrito porque usa la tabla `accidentes`. Los modelos Spark y la cartografía local siguen siendo artefactos independientes.
