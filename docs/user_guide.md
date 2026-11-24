# Guía de ejecución local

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
python src/01-accident_weather_pipeline.py
python src/validate_weather_pipeline.py data/processed/01-accidentes_meteorologia_ordenado.csv
```

El pipeline lee los CSV de `data/accidentes/`, `data/meteorologia/` y `data/estaciones/`, y aplica `config/districts.json`. Escribe `data/processed/01-accidentes_meteorologia_ordenado.csv`. Rechaza una ruta de salida que ya exista. Para generar otra copia y validarla:

```bash
python src/01-accident_weather_pipeline.py --output data/processed/01-accidentes_meteorologia_revision.csv
python src/validate_weather_pipeline.py data/processed/01-accidentes_meteorologia_revision.csv
```

Las opciones `--data-dir` y `--config` permiten seleccionar otra raíz con la misma estructura de entradas y otro archivo de configuración. El validador recibe el CSV como argumento y cuenta las filas totales y las que tienen alguna variable meteorológica.

## Generar y validar el panel distrito-hora

Con el mismo entorno, desde la raíz del repositorio:

```bash
python src/02-build_district_hour_panel.py
python src/02-build_district_hour_panel.py --validate-only
```

El primer comando lee las fuentes originales, valida el resultado tras releerlo con Spark y guarda el Parquet en `data/processed/02-panel_distrito_hora/` y el CSV en `data/processed/02-panel_distrito_hora.csv`. El segundo comprueba el esquema, las claves, las etiquetas, el periodo y la cobertura en una salida ya guardada. La reconciliación con los expedientes de origen se comprueba durante la generación. Para repetir el proceso sin sobrescribir el panel, indica otra ruta con `--output`, también al validarla.

Para exportar solo el CSV a partir del Parquet existente:

```bash
python src/02-build_district_hour_panel.py --export-csv
```

El CSV usa UTF-8, separador `;` y campos vacíos para los valores ausentes. El archivo completo supera el límite de 1.048.576 filas por hoja de Excel. Para consultarlo entero, usa un visor de CSV o impórtalo con una consulta que filtre las filas.

## Generar el informe interactivo EDA V2

Con Python y el entorno virtual activo, instala las bibliotecas de análisis si aún no están disponibles. Ejecuta desde la raíz del repositorio.

```bash
python -m pip install numpy pandas plotly
python src/eda.py
```

El comando lee `data/processed/01-accidentes_meteorologia_ordenado.csv` y `data/processed/02-panel_distrito_hora.csv` por bloques. Esta ruta usa los CSV y funciona sin iniciar Java o Spark. Si solo tienes el panel Parquet, usa primero `python src/02-build_district_hour_panel.py --export-csv`.

Abre [eda_v2.html](../reports/eda/eda_v2.html) en el navegador. El archivo incluye Plotly y funciona sin conexión. Cada ejecución actualiza el HTML.

## Entrenar y evaluar el modelo base de Spark ML

```bash
python src/03-train_baseline.py
PYTHONPATH=src python -m unittest discover -s tests -p test_baseline.py
```

Ejecuta el paso 03 después de completar los pasos 01 y 02. `03-train_baseline.py` ejecuta el entrenamiento del modelo base.

El entrenamiento lee `data/processed/02-panel_distrito_hora/` y ajusta las transformaciones, la regresión logística y las frecuencias históricas con 2019–2024. Evalúa ambas estimaciones en 2025 y reserva 2026. Los predictores son código de distrito, hora local, día de la semana (lunes = 1) y mes. El día de la semana y la hora siguen el calendario de Europe/Madrid. Las dos ocurrencias de una hora repetida comparten predictores y se distinguen por el instante.

La ejecución guarda en `data/processed/03-modelo_base/` el pipeline recargable (`modelo/`), las frecuencias por distrito, hora y día de la semana (`frecuencias_historicas/`), las predicciones por clave (`predicciones_2025/`) y `metricas.json`. El comando acepta `--panel` y `--output` para elegir las rutas. Usa otro directorio de salida para repetir el entrenamiento.

`metricas.json` incluye `anios_entrenamiento` con los seis años de 2019 a 2024, ambos incluidos, `explicaciones` con un glosario breve y `resumen_validacion` con una lectura de los resultados de 2025. Se mantienen las métricas numéricas y los diagnósticos de ajuste de nuevas ejecuciones. No se genera HTML.

Para añadir las explicaciones a una ejecución existente, sin volver a entrenar:

```bash
python src/03-train_baseline.py --explain-only
```

Puedes indicar otra ruta con `--output`. Se actualiza solo `metricas.json`, conservando los valores calculados; no se reconstruyen diagnósticos de ajuste ausentes.

Para inferencia, carga `modelo/` con `PipelineModel.load` y llama a `transform` sobre un DataFrame con las cuatro columnas predictoras enteras. El segundo elemento de `probability` es la probabilidad de que se registre al menos un accidente. La frecuencia histórica global y el umbral común se guardan en el campo `umbral`. Se clasifica como positiva una probabilidad estrictamente superior al umbral. En la calibración, cada `tramo` de índice `i` representa el intervalo desde `i / 10` hasta `(i + 1) / 10`, con el extremo superior excluido salvo para el último tramo.

El comando de pruebas anterior comprueba solo la fase dos. La prueba sintética comprueba los cortes, las columnas y el recorrido de entrenamiento, evaluación y guardado con recarga.

## Paso 04 — Ejecutar y distinguir los modelos

Cada script numerado contiene su propio flujo de preparación, entrenamiento, evaluación y guardado; no hay entradas que solo llamen a otro ejecutor. Se comparten las métricas y la transformación meteorológica de `weather_features.py`.

Esta numeración continúa los pasos manuales 01, 02 y 03; no cambia los cortes temporales de la hoja de ruta. Con el entorno virtual activo y Java 11 configurado, ejecuta cada comando por separado. Espera a que termine antes de ejecutar el siguiente.

| Paso | Comando desde la raíz | Modelo | Variables | Salida en `data/processed/` |
|---|---|---|---|---|
| 04.1 | `python src/04.1-train_weather.py` | LR_METEO: Logistic Regression | Distrito, calendario y meteorología | `04.1-modelo_meteorologico/` |
| 04.2 | `python src/04.2-train_rf_a.py` | RF_A: Random Forest | Distrito y calendario | `04.2-rf_a/` |
| 04.3 | `python src/04.3-train_rf_b.py` | RF_B: Random Forest | Distrito, calendario y meteorología | `04.3-rf_b/` |
| 04.4 | `python src/04.4-train_gbt_a.py` | GBT_A: Gradient Boosted Trees | Distrito y calendario | `04.4-gbt_a/` |
| 04.5 | `python src/04.5-train_gbt_b.py` | GBT_B: Gradient Boosted Trees | Distrito, calendario y meteorología | `04.5-gbt_b/` |

Random Forest combina muchos árboles; GBT añade árboles sucesivos que corrigen errores del conjunto anterior. A significa sin meteorología y B con meteorología. Las variantes con meteorología usan temperatura, precipitación, humedad y viento observados durante la hora objetivo: son experimentos retrospectivos. El tratamiento de ausencias se ajusta solo con entrenamiento y conserva indicadores de medición ausente.

Cada carpeta tiene `metricas.json` con identidad del modelo, variables, seis años de entrenamiento, umbral, explicaciones de las medidas y evaluación de 2025. El paso 04.1 compara con las dos referencias del 03. Cada árbol se compara con esas dos referencias y con la regresión meteorológica del 04.1 sobre las mismas claves. No se genera HTML. También se guardan predicciones por distrito y hora; el pipeline recargable queda en `modelo/` para LR_METEO y en `RF_A/`, `RF_B/`, `GBT_A/` o `GBT_B/` para cada árbol.

Los árboles prueban dos configuraciones por variante: RF usa 50 árboles/profundidad 5 o 100/profundidad 10; GBT usa 30 etapas/profundidad 3 o 60/profundidad 5. Se ajustan candidatos con 2019–2023, se elige en 2024 por mayor PR-AUC (menor Brier si empatan) y se reajusta el ganador con los seis años 2019–2024. El JSON guarda los candidatos, sus métricas de 2024 y la configuración elegida; la terminal muestra el modelo en curso y resultados. 2025 solo evalúa y 2026 queda reservado. Semilla 42.

Los pasos 04.2–04.5 requieren completar 04.1; después son independientes entre sí. Ejecutar un paso no vuelve a entrenar los anteriores. Cada árbol usa ocho hilos locales y 5 GiB de heap del driver. Para repetir una ejecución, usa `--output` con un directorio nuevo. Los pasos posteriores leen las rutas numeradas predeterminadas del 02, 03 y 04.1.

Pruebas sintéticas de las etapas meteorológica y de árboles:

```bash
PYTHONPATH=src:tests python -m unittest test_weather test_tree_models
```

Validación local del 24 de noviembre de 2026: las diez pruebas de `PYTHONPATH=src:tests python -m unittest discover -s tests` pasaron, incluidas las de streaming. La suite sintética verifica la imputación meteorológica, la selección temporal, la recarga y la publicación independiente de RF_A, RF_B, GBT_A y GBT_B, incluido el rechazo de salidas existentes. Los cinco entrenamientos completos con datos reales quedan para la ejecución manual; esta comprobación no demuestra sus resultados.

## Comparar el modelo meteorológico con las referencias de 2025

Desde la raíz y con el entorno anterior, ejecuta la fase 2 si aún falta su directorio de salida. Después ejecuta:

```bash
python src/04.1-train_weather.py
```

El comando utiliza el Parquet del panel y las predicciones guardadas de fase 2. Acepta `--panel`, `--baseline` y `--output`. Para repetirlo selecciona otra salida. En `data/processed/04.1-modelo_meteorologico/` quedan el pipeline recargable, las tres predicciones por distrito e instante, `comparacion.md` y `metricas.json` con calibración, matriz de confusión y número de valores ausentes o inválidos por magnitud. La comparación usa el umbral de fase 2 y todas las casillas de 2025, incluidas las que carecen de mediciones.

La regresión recibe las cuatro columnas de distrito y calendario más temperatura, precipitación, humedad relativa y velocidad del viento de la misma hora. Es un uso retrospectivo. La predicción anticipada requeriría entrenar y evaluar con observaciones previas o pronósticos disponibles al emitir la predicción. La prueba sintética se incluye en el comando del paso 04.

## Paso 05 — Structured Streaming con históricos de 2026

Es una reproducción simulada con Spark Structured Streaming real: usa `readStream`, `writeStream`, ventanas de una hora y dos checkpoints. No es una fuente de accidentes en tiempo real. `05-streaming.py` contiene la producción, el control y la evaluación; `replay_stream.py` contiene las consultas y los consumidores efectivos.

Necesita el panel del 02 y GBT_A del 04.4, con su `metricas.json`. Si falta el modelo, ejecuta primero:

```bash
python src/04.4-train_gbt_a.py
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

La salida predeterminada es `data/processed/05-streaming/2026-03-15/`. `nueva` requiere una ruta que no exista. Para repetir desde cero conserva la ejecución anterior y añade `--salida data/processed/05-streaming/2026-03-15-revision` a todos los comandos de esa copia.

Completa la jornada y valida contra el panel batch:

```bash
python src/05-streaming.py reanudar 2026-03-15
python src/05-streaming.py validar 2026-03-15
cat data/processed/05-streaming/2026-03-15/evaluacion.json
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

Validación local del paso 05: cinco pruebas sintéticas aprobadas. Se verificaron ambas consultas con inferencia GBT_A, parada tras una hora, recuperación de checkpoints, conservación de la primera predicción y del identificador de consulta, conciliación de cuatro franjas y rechazo de un artefacto modificado. No se ejecutó la jornada real con el modelo del 04.4, que todavía falta en las salidas locales.

La demostración histórica documentada con la versión anterior cubrió el 15 de marzo, 504 franjas y recuperación entre procesos. No implica que el paso 05 actualizado ya se haya ejecutado con el modelo nuevo y los datos reales; comprueba su estado local mediante los comandos anteriores.
