# Bitácora de decisiones

A partir del 19 de noviembre de 2026 registraremos aquí las decisiones técnicas importantes del proyecto.

## Plantilla

### DEC-XXX — Título

**Fecha:**

**Contexto:**

**Decisión:**

**Motivo:**

**Consecuencias:**

### DEC-001 — Clave temporal del panel

**Fecha:** 19 de noviembre de 2026.

**Contexto:** Los CSV de accidentes no incluyen el offset de las horas repetidas de otoño.

**Decisión:** Usar instantes absolutos en Parquet y derivar el calendario en Europe/Madrid. Conservar ambas horas de otoño y asignar el accidente ambiguo a la primera, como en el batch. Excluir del recuento los expedientes sin distrito asignable o sin hora válida en el periodo y mostrar su total.

**Motivo:** Mantener una clave inequívoca por distrito-hora y reconciliar recuentos sin repartir expedientes arbitrariamente.

**Consecuencias:** El calendario local puede repetir una etiqueta de hora. La primera ocurrencia es una convención y no confirma el instante real del accidente.

### DEC-002 — Referencia y umbral del modelo base

**Fecha:** 23 de noviembre de 2026.

**Contexto:** La fase dos compara una regresión logística con una estimación histórica sobre las mismas casillas de 2025.

**Decisión:** Usar categorías para las cuatro entradas de la regresión. Calcular la referencia como la proporción de positivos por distrito, hora local y día de la semana en 2019–2024. Para combinaciones ausentes, usar la proporción global de ese periodo. Aplicar esa proporción global como umbral común y clasificar como positiva una probabilidad estrictamente superior.

**Motivo:** La referencia recoge patrones semanales por distrito y el umbral se puede fijar con entrenamiento antes de evaluar en 2025. PR-AUC y Brier complementan las métricas dependientes del umbral.

**Consecuencias:** El umbral expresa riesgo por encima de la frecuencia global de entrenamiento. Queda fijado para reproducir la evaluación y no representa una decisión operativa sobre cuándo emitir alertas.

### DEC-003 — Experimento retrospectivo con cuatro mediciones

**Fecha:** 23 de noviembre de 2026.

**Decisión:** Añadir temperatura, precipitación, humedad relativa y velocidad del viento a la misma regresión de fase 2. Conservar todas las casillas e imputar cada ausencia con la media válida de 2019–2024 y un indicador binario. Como regla de plausibilidad del experimento se admiten, inclusive, −40 a 60 °C, 0 a 300 mm por hora, 0 a 100 % y 0 a 100 m/s. Los valores fuera de estos intervalos, NaN e infinitos se tratan como ausentes. La precipitación observada cero conserva su valor y su indicador de observación.

**Motivo y alcance:** Una sola comparación emparejada mide el cambio conjunto de mediciones y disponibilidad al umbral ya fijado. Las cuatro mediciones describen la hora objetivo y solo sirven para este experimento retrospectivo. El efecto de la cobertura de estaciones queda incluido en la comparación.

### DEC-004 — Selección temporal de los modelos de árboles

**Diseño del experimento.** Usar dos configuraciones por familia y conjunto de entradas para limitar el coste local a ocho ajustes internos y cuatro reajustes finales. Para RF se comparan 50 árboles de profundidad 5 y 100 de profundidad 10. Para GBT se comparan 30 iteraciones de profundidad 3 y 60 de profundidad 5. Los dos parámetros cambian juntos. La comparación mide el efecto de cada configuración completa.

**Selección.** Elegir por mayor PR-AUC de 2024 tras ajustar con 2019–2023, con menor Brier como desempate. Reajustar los ganadores con 2019–2024 y aplicar el umbral establecido en la fase 2. Usar índices nominales para distrito, hora, día y mes, con las mismas reglas meteorológicas de la fase 3. Las variantes B son retrospectivas.

### DEC-005 — Orden de emisión y revelación en la reproducción de 2026

El calendario independiente emite para los 21 distritos al inicio de cada hora física. Solo después de persistir esas predicciones se publica la observación agrupada del panel para esa franja. La llegada simulada de los grupos y del marcador de cierre es el final de la hora. Esta convención permite representar ceros y evita atribuir minutos de ocurrencia a recuentos horarios.

Cada día tiene dos consultas con checkpoints propios. Las salidas por hora son atómicas y una repetición del mismo lote verifica el contenido existente. Reanudar conserva la identidad del flujo. Iniciar otra simulación utiliza un directorio nuevo. El modelo de inferencia es el pipeline GBT-A guardado y se usa el umbral íntegro del experimento.

### DEC-006 — Orden manual de ejecución

**Fecha:** 24 de noviembre de 2026.

**Decisión:** Continuar los prefijos 01 y 02 elegidos por el equipo con `src/03-train_baseline.py` y la salida `data/processed/03-modelo_base/`. La entrada lee `02-panel_distrito_hora/`. Mantener `train_baseline.py` como módulo compartido para conservar los imports de pruebas y modelos posteriores, sin duplicar entrenamiento. Actualizar los consumidores del modelo base y la guía con las rutas numeradas.

**Alcance:** Cambian los nombres de ejecución y las rutas; se conservan features, cortes temporales y métricas. No se mueven ni sobrescriben datos existentes.

### DEC-007 — Informe legible del modelo base

**Fecha:** 24 de noviembre de 2026.

**Decisión:** El paso 03 genera un HTML autocontenido junto a las métricas y el modelo, con definiciones técnicas e interpretación de validación frente a la frecuencia histórica. Guardar también iteraciones y función objetivo en nuevas ejecuciones. Permitir `--report-only` para crear el HTML desde métricas existentes sin entrenar ni alterar el modelo.

**Alcance:** No cambian los predictores, los cortes, el umbral ni los cálculos de evaluación. Distinguir diagnóstico de optimización de rendimiento fuera de muestra; no atribuir significación estadística a diferencias descriptivas ni inventar diagnósticos antiguos.

### DEC-008 — Explicaciones breves en el JSON

**Fecha:** 24 de noviembre de 2026.

**Decisión:** Por preferencia del equipo, sustituir la generación HTML de DEC-007 por `explicaciones`, `resumen_validacion` y los seis `anios_entrenamiento` explícitos en `metricas.json`. Conservar los valores numéricos y los límites `entrenamiento` por compatibilidad. `--explain-only` actualiza ejecuciones existentes sin entrenar; `--report-only` queda como alias. No eliminar los HTML ya existentes.

### DEC-009 — Ejecución individual de los modelos del paso 04

**Fecha:** 24 de noviembre de 2026.

**Decisión:** Añadir entradas 04.1 a 04.5 para regresión meteorológica, RF_A, RF_B, GBT_A y GBT_B, con salidas numeradas separadas y métricas JSON explicadas. Cada árbol reutiliza la selección temporal existente, evalúa con las mismas referencias de 2025 y no vuelve a entrenar otras variantes. Mantener el experimento conjunto como alternativa compatible. Los módulos de modelado cargan el paso base numerado mediante importlib porque el equipo renombró su implementación.

**Alcance:** Se conservan candidatos, semilla, cortes temporales, umbral, variables y reglas de ausencias. Meteorología de la hora es retrospectiva. La reproducción de streaming existente sigue esperando la salida del experimento conjunto; las salidas individuales deberán indicarse o conectarse antes de esa demostración. No se mueven ni eliminan datos ni modelos.

### DEC-010 — Flujo completo en cada script de modelado

**Fecha:** 24 de noviembre de 2026.

**Decisión:** A petición del equipo, sustituir los cinco lanzadores 04.* por scripts que contienen su propio entrenamiento, selección, evaluación y guardado. Retirar `train_weather.py`, `compare_tree_models.py` y `tree_experiment.py` tras inventariar sus consumidores y actualizar imports, pruebas y guía. Se acepta repetir el flujo explícito entre variantes para facilitar su lectura individual; se mantienen las utilidades de métricas y la preparación meteorológica compartida en `weather_features.py` (transformaciones reales, sin ejecutar otro entrenamiento). Esta decisión sustituye el ejecutor conjunto de DEC-009.

**Efectos:** Se conservan nombres de ejecución, rutas individuales, parámetros, cortes y reglas de evaluación. La reproducción carga ahora el GBT_A de `04.4-gbt_a/`. Se corrigen sus imports a los pasos numerados. No se eliminan datos ni resultados ya guardados.

**Validación:** Diez pruebas sintéticas aprobadas: entrenamiento base, imputación, selección temporal, recarga y publicación de las cuatro variantes independientes, y recuperación de streaming. Los comandos `--help` de las cinco entradas funcionan. No se ejecutaron entrenamientos completos sobre datos reales.

### DEC-011 — Paso 05 de reproducción histórica

**Fecha:** 24 de noviembre de 2026.

**Decisión:** Mover el productor y control completo de `replay_day.py` a `05-streaming.py`, actualizar imports de pruebas y guía, y conservar `replay_stream.py` como módulo efectivo de consultas. Guardar nuevas ejecuciones en `05-streaming/`. Añadir comprobación de requisitos antes de crear salidas y consulta de estado sin Spark. El requisito es GBT_A del paso 04.4 y el panel del 02: no se entrena durante el streaming.

**Reproducibilidad:** Manifiesto versión 2 con huella SHA-256 del modelo y sus métricas para impedir reanudar con otro artefacto. No modificar ni eliminar ejecuciones antiguas versión 1; no son reanudables con la nueva versión. Métricas JSON con explicaciones y alcance del tramo reproducido. Preservar emisión antes de observación, instantes Europe/Madrid y checkpoints reales.

**Validación del paso 05:** Cinco pruebas sintéticas aprobadas (`test_replay` y `test_streaming_flow`), incluida inferencia GBT_A en dos consultas, parada/reanudación, conservación de la predicción y del ID de consulta, conciliación y rechazo de cambios del artefacto. La comprobación de entradas reales identifica la ausencia del modelo 04.4 antes de crear salidas. La jornada real queda pendiente de la ejecución manual.
