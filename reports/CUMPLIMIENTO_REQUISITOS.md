# Cumplimiento académico del proyecto

Auditoría del árbol de trabajo local, 20 de noviembre de 2026. **Los dos requisitos obligatorios están pendientes.** La integración de fuentes ya funciona y el panel distrito-hora está disponible para entrenar. El [README](../README.md) aún describe el panel como pendiente, mientras que el [código](../src/02-build_district_hour_panel.py), la [hoja de ruta](../docs/roadmap.md) y la validación del Parquet confirman su estado actual.

## Matriz de cumplimiento

| Requisito | Estado | Evidencia en el repositorio | Qué falta | Prioridad |
|---|---|---|---|---|
| Obligatorio · Spark ML | **PENDIENTE** | Panel etiquetado y cortes definidos en [AGENTS.md](../AGENTS.md). No se encontró código que use `pyspark.ml`, pipeline de entrenamiento ni artefactos o métricas de un modelo. | Ajustar, evaluar y guardar un clasificador con separación cronológica efectiva. | Alta |
| Obligatorio · Structured Streaming | **PENDIENTE** | Los scripts de [batch](../src/01-accident_weather_pipeline.py) y del [panel](../src/02-build_district_hour_panel.py) procesan datos estáticos. La [hoja de ruta](../docs/roadmap.md) prevé reproducir 2026. | Implementar y demostrar una consulta incremental con fuente de eventos, salida y checkpoint. | Alta |
| Adicional 1 · Integración de fuentes | **CUMPLIDO** | [Accidentes](../src/accidents.py), [estaciones](../src/stations.py) y [meteorología horaria](../src/weather.py) alimentan el CSV integrado y el panel. Ambos productos se validaron en esta auditoría. | Confirmar la equivalencia horaria de las fuentes y la disponibilidad de las mediciones si se usan para pronóstico anticipado. | Media |
| Adicional 2 · Comparación de Spark ML con Dask o Ray | **PENDIENTE** | No se encontró código ni dependencia declarada de Dask o Ray en el proyecto. [Dependencias](../requirements.txt) | Si se elige este adicional, comparar con uno de los dos usando el mismo conjunto, corte temporal y métricas. | Baja |
| Adicional 3 · Comparación de Structured Streaming con Flink | **PENDIENTE** | No se encontró código, configuración ni dependencia declarada de Flink. [Dependencias](../requirements.txt) | Si se elige, reproducir el mismo flujo y contrastar resultados y comportamiento. | Baja |
| Adicional 4 · Ingesta con Kafka | **PENDIENTE** | No se encontró productor, consumidor, configuración de broker ni dependencia de conector Kafka declarada para el proyecto. [Dependencias](../requirements.txt) | Si se elige, publicar la reproducción en un tópico y verificar consumo y recuperación. | Baja |
| Adicional 5 · Desarrollo asistido por IA | **PARCIAL** | [AGENTS.md](../AGENTS.md) reúne las reglas de Python y PySpark, los criterios de validación y las instrucciones de pruebas. [Catálogo](../docs/dataset.md), [guía local](../docs/user_guide.md) y validadores batch disponibles. | Incorporar pruebas unitarias y de integración con datos sintéticos y un workflow en `.github/workflows/`. Actualizar el estado del panel en README. | Media |

## Qué existe y qué se pudo verificar

**Spark ML.** El panel contiene `label`, distrito y calendario. El corte 2019–2024 para entrenamiento, 2025 para validación y 2026 para demostración y evaluación final es una decisión documentada. Todavía no se aplica en un pipeline ML. No hay evidencia local de ajustes de modelos, modelos guardados, predicciones evaluadas ni métricas. Para el requisito basta una referencia real de distrito y calendario ajustada en 2019–2024 y evaluada en 2025, con resultados reproducibles. Excluir `num_accidentes` y los atributos que solo se conocen después del accidente. La comparación meteorológica puede hacerse después como experimento retrospectivo si utiliza mediciones de la propia hora.

**Structured Streaming.** No se hallaron usos de `readStream` ni `writeStream`, una fuente de eventos configurada, micro-lotes, procesamiento incremental, ventanas temporales de streaming o checkpoints. Tampoco hay salida o registro de una demostración ejecutada. La copia parcial de 2026 es la fuente histórica propuesta. Una primera demo puede agregar eventos por ventanas horarias de tiempo de evento leyendo archivos publicados por tandas, producir resultados incrementales y comprobar la recuperación desde un checkpoint. Inferencia, Kafka y Flink pueden incorporarse después de verificar la consulta básica.

**Comprobaciones ejecutadas.** Con Python 3.10.12, PySpark 3.5.7 y Java 11, se desactivó `SPARK_HOME` para usar la distribución del entorno virtual y se permitió la conexión local de Spark. Estos comandos se ejecutaron desde la raíz sobre salidas existentes.

| Comando | Resultado |
|---|---|
| `.venv/bin/python src/build_district_hour_panel.py --validate-only` | Validó el esquema, los distritos del catálogo, el periodo, las claves y la etiqueta frente al recuento. **1.411.179 claves únicas** en 21 distritos, del 01/01/2019 al 31/08/2026. Hubo 138.954 positivas, 1.272.225 negativas y 151.712 accidentes registrados. |
| `.venv/bin/python src/validate_weather_pipeline.py data/processed/accidentes_meteorologia_ordenado.csv` | Leyó **151.716 filas**, con alguna magnitud en **103.499**. El expediente se omite en la exportación y este comando no comprueba su unicidad. |
| `.venv/bin/python -m unittest discover -v` | Detectó **0 pruebas**. No existe `tests/` ni un workflow de GitHub Actions local. Los dos validadores anteriores son comprobaciones ejecutables de datos. |

**Integración de fuentes.** El código consolida expedientes y agrega mediciones de la fuente horaria independiente antes de unir ambas por la izquierda a la cuadrícula, con clave de distrito e instante y calendario en `Europe/Madrid`. La cardinalidad comprobada del panel es la esperada por año y distrito. Hay alguna medición en **918.640** casillas (65,10 %), incluidas **824.190** sin accidente registrado. **492.539** casillas carecen de todas las magnitudes. La precipitación ausente se conserva como nula y se distingue del cero observado. El [registro previo de Spark](audit/spark_statistics.json) documenta 151.716 claves de expediente distintas tras la unión batch y el [catálogo](../docs/dataset.md) explica los cuatro expedientes sin distrito asignable que quedan fuera del panel.

**Alcance de la verificación.** Se leyó el Parquet y el CSV integrado guardados. La conciliación completa contra los originales, la equivalencia temporal de H01–H24 con los registros de accidentes y la disponibilidad de observaciones al emitir una predicción quedaron fuera de la ejecución. La guía permite reproducir los procesos batch y documenta la instalación adicional del EDA. `requirements.txt` solo declara PySpark, y el entorno virtual inspeccionado carece de NumPy, pandas y Plotly. Se revisaron el código y el HTML del EDA existente sin regenerarlo ni probar su renderizado en navegador. El panel procesado se ignora en Git y requiere generarse o recuperarse en otra copia.

## Estado de Plotly Dash

No existe una aplicación Dash, sus callbacks ni una dependencia declarada de Dash. El [EDA interactivo guardado](eda/eda_v2.html) es un HTML autónomo generado por [`src/eda.py`](../src/eda.py). Dash es la capa de presentación del proyecto. El cumplimiento de Spark ML y Structured Streaming se demuestra ejecutando ambos procesos.

| Componente previsto | Evidencia actual |
|---|---|
| Calidad de estaciones meteorológicas | El EDA muestra ausencias por magnitud, cobertura por distrito, año y clase, y distritos sin estación asignada. Falta un análisis de calidad desglosado por estación. |
| Mapa de accidentes por distrito | Hay barras por distrito y una matriz distrito-año en el EDA. El mapa geográfico está pendiente. |
| Mapa animado de acumulación diaria | Propuesta. No se encontró mapa, animación ni serie acumulada diaria para este componente. |
| Comparación con y sin precipitación | El EDA compara estados de precipitación entre horas con y sin accidentes, separando ausencia, cero, lluvia y valores negativos. Una vista de tasas de accidente por estado de lluvia requeriría usar las horas de cada estado como denominador. |
| Evolución anual, mensual y semanal | Existen recuentos anuales y serie mensual, además de un perfil por día de la semana. Falta una serie cronológica por semana. |
| Predicción interactiva | Propuesta. Depende de disponer de un modelo guardado y cargable. |
| Actualización progresiva | Propuesta. Depende de disponer de resultados incrementales del flujo. |

## Orden de trabajo

Las rutas nuevas de esta tabla son propuestas. Posponer Kafka y las comparativas con Dask, Ray y Flink hasta contar con las dos demostraciones obligatorias.

| Orden y objetivo | Archivos o módulos afectados | Dependencias | Complejidad | Resultado verificable |
|---|---|---|---|---|
| 1. Entrenar y evaluar el clasificador de referencia con distrito y calendario. | Nuevo `src/train_baseline.py`, Parquet existente como entrada, modelo y métricas de salida. | Panel ya validado. | Media | Modelo cargable, probabilidades en 2025 y métricas guardadas de discriminación y calibración, con cada intervalo documentado y 2026 reservado. |
| 2. Demostrar Structured Streaming con reproducción histórica de 2026. | Nuevo `src/replay_2026.py` y `src/stream_accidents.py`, salida agregada y checkpoint local. | Copia local 2026. El modelo de la tarea 1 solo se necesita para incorporar inferencia. | Media | Al menos dos micro-lotes con datos, resultados horarios que concilien con una muestra batch y reinicio desde checkpoint sin repetir resultados publicados. |
| 3. Consolidar el adicional de IA con pruebas y CI. | `tests/`, `.github/workflows/`, `README.md` y `docs/user_guide.md`. | Las pruebas del panel pueden empezar ya. Añadir las de ML y streaming cuando estén disponibles. | Media | Pruebas unitarias de etiqueta y tiempo, integración sintética de los recorridos críticos, CI en verde y comandos reproducibles. |
| 4. Integrar las visualizaciones y salidas verificadas en Dash. | Nuevo módulo Dash, figuras reutilizables de `src/eda.py`, dependencias y guía. | Agregados del EDA y geometrías para los mapas. Modelo y salida del flujo para las vistas predictivas. | Media | App con visualizaciones, predicción para un distrito y hora elegidos y vista que se actualiza al llegar resultados de otro micro-lote. |
