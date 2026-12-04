# Hoja de ruta — Predicción de accidentes de tráfico y meteorología en Madrid

El proyecto permitirá a un analista de movilidad y seguridad vial del Ayuntamiento de Madrid explorar la distribución histórica, temporal y geográfica de los accidentes, estudiar su relación con la meteorología, estimar la probabilidad de que se registre al menos un accidente por distrito y hora, y observar una reproducción histórica en el dashboard.

**Alcance académico.** Python y PySpark para preparar datos, Spark ML para entrenar, evaluar y reutilizar modelos, Structured Streaming para procesar eventos de forma incremental, Plotly para los gráficos y Plotly Dash para la interfaz. Los dos requisitos académicos obligatorios se demostrarán con ejecuciones reproducibles de Spark ML y Structured Streaming. Se priorizan la integración de fuentes y el desarrollo asistido por IA. Kafka y las comparaciones con Dask, Ray o Flink quedan como ampliaciones opcionales.

**Cortes para todos los experimentos.** Entrenar y ajustar transformaciones con **2019–2024**, validar con **2025** y reservar **enero–agosto de 2026** para evaluación final y reproducción histórica. Los datos de 2026 quedan fuera del ajuste de modelos, transformaciones y umbrales.

**Forma de trabajo.** Seguir [AGENTS.md](../AGENTS.md) con scripts pequeños y lineales, funciones de una responsabilidad, comentarios en español con cabeceras QUÉ / POR QUÉ e inspecciones ligeras. Mantener una arquitectura sencilla y añadir pruebas unitarias y de integración con cada funcionalidad importante.

## Fase 1 — Preparación de datos

- [x] Consolidar los accidentes municipales a una fila por expediente y guardar el CSV batch enriquecido.
- [x] Procesar las mediciones horarias municipales y el catálogo de estaciones, y agregar la meteorología por distrito y hora.
- [x] Construir el panel distrito-hora de enero de 2019 a agosto de 2026, con calendario en `Europe/Madrid`, recuento y `label` binaria. Una franja sin registros se interpreta como cero accidentes registrados.
- [x] Incorporar meteorología de la fuente independiente a franjas con y sin accidentes, preservando la diferencia entre medición ausente y valor observado cero.
- [x] Guardar el panel en Parquet y CSV y validar el esquema, las claves, los recuentos, la etiqueta y la cobertura meteorológica.

**Panel verificado.** 1.411.179 observaciones en 21 distritos, 138.954 positivas, 1.272.225 negativas, 151.712 accidentes contabilizados y 918.640 observaciones con alguna medición meteorológica. Se usan las copias locales y se toma como base la consolidación existente. Reabrir duplicados o la revisión de datos solo ante un fallo concreto. [Catálogo de datos](dataset.md) · [Validación del panel](../reports/eda/ayuntamiento/eda.html)

### Rama opcional de preparación: AEMET diario

- [x] Implementar 01.2 para seleccionar estaciones del municipio con polígonos oficiales y auditar distritos sin estación.
- [x] Implementar 01.3 para descargar por bloques mensuales los diarios 2019–2026 disponibles, con reanudación y metadatos.
- [x] Implementar 02.2 para crear accidentes enriquecidos y panel distrito-día alternativos, conservando el pipeline horario actual.
- [x] Obtener la descarga real y generar el panel diario de 02.2.
- [x] Preparar 02.3 con todos los años completos de los cinco distritos con estación y reconstruir la lluvia alrededor del pico UTC con los supuestos acordados.
- [x] Comparar la regresión base por estación (03.2) con las regresiones meteorológicas y el bosque aleatorio AEMET (04.2, 04.4 y 04.6) con las mismas horas de validación.
- [ ] Revisar la equivalencia temporal de los diarios (especialmente precipitación de 07 a 07) antes de definir un experimento de modelado diario.

Esta rama no cambia la granularidad ni los modelos de las fases siguientes. [Guía de AEMET](user_guide.md).

## Fase 2 — Spark ML: modelo base

- [x] Preparar el código de distrito, la hora del día, el día de la semana y el mes. Usar `label = 1` cuando haya al menos un accidente registrado y `0` en caso contrario. Mantener fuera de las features el expediente, `num_accidentes`, `label` y la información posterior al accidente.
- [x] Entrenar en 2019–2024 una regresión logística en Spark ML y calcular una referencia histórica sencilla con el mismo periodo.
- [x] Evaluar y comparar ambas en 2025 con precision, recall, F1, PR-AUC, matriz de confusión y calibración de probabilidades. Fijar el umbral de evaluación antes de usar 2026.
- [x] Guardar el modelo entrenado con sus transformaciones de inferencia, las predicciones y las métricas. Verificar que el modelo se puede cargar y reutilizar.
- [x] Probar el corte temporal, las columnas predictoras y el recorrido de entrenamiento, evaluación y recarga con datos sintéticos.

**Validación 2025.** Se evaluaron 183.960 casillas, con 19.772 positivas. La regresión obtuvo PR-AUC 0,19145 y Brier 0,09211. La referencia histórica obtuvo PR-AUC 0,19190 y Brier 0,09194. Se verificaron la recarga y el recorrido con datos sintéticos en local. La ejecución en CI sigue pendiente. [Guía de ejecución](user_guide.md#entrenar-y-evaluar-el-modelo-base-de-spark-ml)

**Dependencia.** Usa el Parquet validado en la fase 1.

## Fase 3 — Spark ML: meteorología

- [x] Añadir a las variables del modelo base temperatura, precipitación, humedad relativa, velocidad del viento y otras magnitudes justificadas. Definir reglas para ausencias y anomalías, manteniendo separado el cero observado, y ajustar las transformaciones con 2019–2024.
- [x] Entrenar y guardar el segundo modelo Spark ML con sus transformaciones. Compararlo con el modelo base en 2025 sobre las mismas observaciones, periodos y métricas. Guardar predicciones y resultados.
- [x] Documentar el experimento retrospectivo con meteorología observada durante la hora. Para la predicción anticipada, usar solo mediciones previas o pronósticos disponibles al emitirla y presentar ambos tipos de resultado como tales.
- [x] Probar el tratamiento de nulos, ceros y anomalías, la disponibilidad temporal de las variables y la equivalencia de las muestras de evaluación.

**Validación 2025.** Comparación sobre las mismas 183.960 casillas, al umbral fijado en fase 2. [Tabla de resultados](../reports/comparacion_entrenamientos.csv)

**Dependencia.** Reutiliza el panel y el esquema de evaluación del modelo base.

- [x] Comparar RF y GBT con y sin meteorología mediante selección temporal en 2024 y evaluación emparejada de siete modelos en 2025. [Resultados y recomendación](../reports/comparacion_entrenamientos.csv)

## Fase 4 — Structured Streaming

- [x] Preparar una fuente que reproduzca los registros históricos de 2026 por orden temporal y entregue eventos progresivamente en micro-lotes.
- [x] Implementar una consulta real con `readStream` y `writeStream`. Agregar por distrito y ventana de una hora según el tiempo del evento, publicar resultados incrementales y configurar checkpoints.
- [x] Contrastar las agregaciones con el batch sobre los mismos eventos. Probar el procesamiento de varios micro-lotes y la recuperación desde un checkpoint sin repetir resultados publicados.
- [x] Cargar el modelo entrenado y generar predicciones con datos disponibles en el instante simulado de emisión. Compararlas cuando se conozcan los accidentes registrados de la hora objetivo y guardar la evaluación acotada de GBT-A sobre las ventanas cerradas del día reproducido.
- [x] Probar con eventos sintéticos las ventanas, el reinicio y el orden entre predicción y observación del resultado. Documentar cómo repetir la demostración con los datos de 2026.

**Alcance verificado.** Jornada del 15 de marzo de 2026, 48 micro-lotes con datos, recuperación entre procesos y 504 claves conciliadas con batch. La evaluación del periodo enero–agosto completo queda pendiente. [Ejecución y resultados](user_guide.md#reproducir-un-día-de-2026-con-gbt-a)

**Dependencias.** La reproducción y la comparación con batch pueden empezar con los datos de 2026. La inferencia requiere un modelo guardado y evaluado. El uso anticipado del modelo meteorológico requiere entradas disponibles antes de la hora objetivo.

## Fase 5 — Dashboard con Plotly Dash

**Estado a 4 de diciembre de 2026.** Vistas descriptivas A–D disponibles y aceptadas por el usuario tras ajustar filtros, mapas y reproducción histórica. Se incorpora la primera versión de Predicción interactiva con las regresiones guardadas 03.1 y 04.1. La tabla de Acumulación diaria conserva únicamente las predicciones calculadas del usuario, por fecha y distritos, sin nueva pestaña, mapa ni temporizador. Structured Streaming se demuestra separadamente con el script 05. [Guía local](user_guide.md).

- [x] Disponer de dos EDA independientes con Plotly. [Ayuntamiento](../reports/eda/ayuntamiento/eda.html) · [AEMET](../reports/eda/aemet/eda.html) · [Código Ayuntamiento](../src/backend/eda_ayuntamiento.py) · [Código AEMET](../src/backend/eda_aemet.py)
- [x] Crear la aplicación Dash con una estructura sencilla. Revisar y reutilizar agregaciones y figuras del EDA V2. Consumir agregaciones preparadas y resultados de Spark, evitando duplicar transformaciones o invocar Spark en cada callback.

### A — Calidad de estaciones meteorológicas

- [x] Mostrar un mapa de estaciones, su calidad y disponibilidad, y una gráfica de disponibilidad con filtros de variable y estaciones (en sustitución de la matriz conjunta, por petición del equipo). Mostrar porcentajes de mediciones válidas, ausentes, no finitas o anómalas, un ranking de estaciones con más incidencias y su distribución territorial. Evaluar cada magnitud sin asumir que corresponde a un sensor físico independiente.

**Etapa 3 implementada.** Calidad de las siete magnitudes municipales sobre casillas publicadas H01–H24, con fecha de origen y sin extrapolar archivos o meses ausentes. Los límites de plausibilidad se reutilizan del modelo para cuatro variables; no se introducen nuevos límites para las demás. Mapa local, disponibilidad filtrable, ranking y desglose de estados disponibles; revisión visual pendiente. [Reglas y ejecución](user_guide.md#dashboard-local--etapa-3-meteorología-y-calidad).

### B — Distribución geográfica de accidentes

- [x] **B1. Mapa de concentración por distrito.** Mostrar recuentos por distrito con filtros por fecha, día de la semana y hora.
- [x] **B2. Mapa animado de acumulación diaria.** Para la fecha elegida, colorear progresivamente en rojo los 21 distritos conforme se acumulan accidentes durante las horas. Incluir selector de fecha, control de hora, reproducción, pausa y reinicio. Graduar la intensidad según el total acumulado y mostrar distrito, accidentes de la hora y acumulado diario. Usar agregaciones distritales en la primera versión y admitir tanto datos históricos como resultados de la reproducción en streaming.

**Etapa 2 implementada (3 de diciembre de 2026).** B1 y versión histórica de B2 disponibles en Dash, con tema claro/oscuro, escala diaria fija y pasos por hora física, incluidos cambios de hora. Ocho pruebas de dashboard/mapas aprobadas y acumulados contrastados con días reales. La versión histórica fue aceptada por el usuario; sus controles se reutilizan para el contraste de predicciones publicadas. El mapa histórico conserva su fuente batch y la tabla utiliza el histórico calculado en Predicción. [Comandos](user_guide.md#dashboard-local--etapa-2-mapas).

**Continuación de etapa 2.** Controles propios de Dash para reproducir, pausar, reiniciar y seleccionar la hora, con fecha, paso y acumulado visibles. Cambio de día en pausa, parada automática al final y consulta de recuentos una vez por fecha. Dieciséis pruebas de dashboard, mapas y EDA aprobadas. La reproducción histórica fue revisada con el usuario; la tabla del histórico de predicciones se integra junto al mapa existente.

### C — Accidentes y precipitación

- [x] Comparar precipitación positiva, precipitación cero y medición ausente. Mostrar en cada grupo el número de accidentes, el número de franjas distrito-hora y la proporción con accidentes sobre las franjas del grupo. Interpretar las diferencias como asociaciones descriptivas.

**Etapa 3 verificada.** Gráfico y tabla con denominadores del panel, más un grupo separado para valores inválidos. Los grupos conservan 1.411.179 franjas, 151.712 accidentes y 138.954 positivas. Veintiuna pruebas de dashboard, mapas, meteorología y EDA aprobadas; callbacks nuevos HTTP 200 con datos reales. La vista es retrospectiva y descriptiva.

**Ampliación de calidad (4 de diciembre de 2026).** Evolución semanal, mensual o anual de incidencias por estado disponible en Calidad meteorológica → Incidencias, sobre publicaciones y con huecos sin imputación. 26 pruebas aprobadas; revisión visual pendiente.

### D — Evolución temporal

- [x] Mostrar series con agregación seleccionable anual, mensual y semanal y filtros por distrito y periodo, para comparar tendencias y estacionalidad.

### E — Predicción interactiva

- [x] Permitir seleccionar distrito, fecha y hora e introducir temperatura, precipitación, humedad, viento y las demás variables utilizadas. Consultar los modelos Spark ML guardados y evaluados y mostrar la probabilidad del modelo histórico, la del meteorológico, su diferencia y el contexto de la estimación, incluido el carácter retrospectivo del escenario cuando corresponda.

**Primera versión (4 de diciembre de 2026).** Pestaña Predicción con controles propios y botón de consulta. Compara probabilidad de las regresiones de calendario (03.1) y meteorología (04.1), mostrando diferencia en puntos porcentuales e imputaciones. Reutiliza una sesión y modelos cargados tras la primera consulta; no entrena. Calendario Europe/Madrid, lunes=1; se rechazan horas inexistentes y ambiguas. El escenario meteorológico se identifica como retrospectivo. Doce pruebas de formulario y aplicación aprobadas y una consulta real a ambos pipelines comprobada; revisión visual de la pestaña pendiente. No incluye selección entre todos los algoritmos ni predicción meteorológica anticipada.

**Día completo.** Botón en Predicción con selección múltiple y curva/tabla para las 23/24/25 horas físicas de cada distrito y fecha. Calendario por defecto; meteorología histórica horaria opcional y retrospectiva. Inferencia en lote sin entrenamiento. Al abrir Acumulación diaria, su tabla conserva el histórico de las horas reproducidas para los distritos calculados, sin mezclarlas con otra ejecución. Consulta real de calendario comprobada para 24 horas; revisión visual pendiente.

**Relación con B2 histórico.** Tras calcular una predicción, se contrasta la decisión al umbral guardado con los accidentes del distrito y hora objetivo. Un botón abre Acumulación diaria en la fecha calculada y recuerda distrito y hora objetivo. Sin datos históricos no se evalúa el acierto. La comparación meteorológica sigue siendo retrospectiva; esta integración no conecta Structured Streaming.

### F — Histórico de predicciones integrado en Acumulación diaria

- [x] Reutilizar los controles existentes y mostrar únicamente predicciones calculadas para el día seleccionado, sin otra pestaña ni selector de modelos/ejecuciones.
- [x] Conservar el contraste de las horas ya reproducidas y los distritos predichos, identificando aciertos y fallos por casilla, sin consultas en segundo plano.

**Simplificación solicitada por el usuario.** La tabla se titula «Predicciones publicadas de este día» y permanece oculta si no hay predicciones diarias para esa fecha. El histórico de la sesión conserva fechas y distritos; recalcular actualiza claves sin duplicarlas. Pausar o retroceder no borra filas; Reiniciar vuelve al principio del contraste visible. Las publicaciones externas de streaming ya no se consultan desde esta tabla. El script 05 y sus artefactos se conservan para la demostración reproducible de Structured Streaming.

**Dependencias.** A–D usan los agregados históricos. E requiere modelos guardados y evaluados; F reutiliza las predicciones calculadas en E. El productor de la fase 4 se mantiene independiente de la interfaz, conforme a la simplificación solicitada.

- [ ] Añadir pruebas de integración al incorporar las vistas. Comprobar filtros y agregaciones, controles del mapa, inferencia con modelos guardados y actualización con salidas de un micro-lote.

## Fase 6 — Calidad, integración y entrega

- [x] Disponer de `AGENTS.md` con el contexto, las guías de programación y las pautas de pruebas, además del catálogo y la guía de ejecución batch y EDA. [Guía de ejecución](user_guide.md)
- [ ] Consolidar las pruebas unitarias y de integración incorporadas durante las fases y ejecutarlas con datos sintéticos en GitHub Actions desde las primeras funcionalidades nuevas.
  - [x] Unificar comprobaciones rápidas en `tests/run_dashboard_checks.py` y añadir integración HTTP del flujo de predicción multidistrito e histórico.
  - [x] Preparar `.github/workflows/dashboard_checks.yml` con las mismas pruebas y sin datos procesados ni entrenamiento.
  - [ ] Comprobar la primera ejecución remota en GitHub Actions después de versionar y subir los cambios.

- [ ] Actualizar la documentación con comandos, entradas y salidas de ML, streaming y Dash. Verificar el recorrido reproducible desde una copia limpia con las fuentes locales.
- [ ] Preparar la demostración completa y comprobar el cumplimiento académico con evidencia de entrenamiento, evaluación y reutilización en Spark ML, y de micro-lotes, resultados y recuperación en Structured Streaming. Mostrar en Dash las seis secciones con sus fuentes y dependencias.

**Dependencias.** Las pruebas y la configuración de CI pueden avanzar con cada fase. La verificación de entrega integra los modelos, el flujo y el dashboard.


**Cierre parcial de calidad (4 de diciembre de 2026).** 49 pruebas Python y regresión JavaScript aprobadas tanto en el workspace como en una copia aislada sin paneles, métricas ni modelos. La nueva integración usa datos sintéticos y predictor simulado; las inferencias reales documentadas siguen siendo comprobaciones separadas. Workflow de GitHub Actions preparado, sin ejecución remota confirmada. La revisión visual final y la demostración completa de Spark ML/Structured Streaming continúan pendientes.
