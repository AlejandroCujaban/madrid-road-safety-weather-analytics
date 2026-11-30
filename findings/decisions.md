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

### DEC-012 — Rama independiente con diarios AEMET

**Fecha:** 24 de noviembre de 2026.

**Petición del equipo:** Crear un dataset nuevo con los accidentes existentes y climatología diaria AEMET del municipio de Madrid entre 2019 y 2026, sin modificar el pipeline actual.

**Decisión:** Añadir 01.1 (inventario y contención en distritos oficiales WGS84), 01.2 (descarga mensual solo de los indicativos seleccionados) y 02.1 (accidentes enriquecidos y panel distrito-día alternativo). Conservar fuentes, metadatos, cobertura y huellas en rutas propias. Los bloques completos se reutilizan y la fecha efectiva se congela para reanudar; otra instantánea permite refrescar o ampliar la descarga. No se extrapola a distritos sin estación.

**Agregación y ausencias:** Media de cada campo numérico entre estaciones del mismo distrito, con soporte por variable. No sumar lluvia entre estaciones; mantener Ip/Acum como nulos numéricos e indicadores, nunca cero. Reutilizar la consolidación de accidentes y la clave de expediente solo internamente. El panel diario contiene ceros en días sin registros únicamente dentro del periodo de accidentes documentado, enero de 2019 a agosto de 2026.

**Límite temporal:** Unión retrospectiva por etiqueta de fecha; los accidentes usan fecha civil Europe/Madrid y AEMET conserva su fecha y periodos meteorológicos, en particular precipitación de 07 a 07. No se convierte el diario en una observación horaria ni se añade a los predictores anticipados actuales. Se mantienen 2019–2024 para ajuste, 2025 para validación y 2026 reservado en un futuro experimento separado.

**Disponibilidad:** El fin solicitado de 2026 se limita a datos potencialmente publicados, dejando cuatro días de margen. El inventario consultado no garantiza todas las estaciones cerradas ni sus posiciones históricas. La API key se lee del entorno y no se guarda. No se dispone de clave en el entorno actual; no se afirma haber descargado ni validado el histórico real.

**Validación:** Nueve pruebas nuevas aprobadas (selección espacial, límites, calendario bisiesto, caché/reanudación, autenticación/red, preservación de Ip/Acum, unicidad, conservación de expedientes y exportación completa). La cartografía oficial real contiene 21 distritos y pasó controles sintéticos interior/exterior. No se modificaron scripts existentes del pipeline ni se descargaron series reales por falta de API key.

**Diagnóstico de conexión:** Añadir progreso por servicio y causa de fallo, cabeceras JSON y User-Agent explícitas, y `--timeout` configurable en 01.1/01.2. Un timeout no se considera falta de datos ni prueba de credenciales inválidas. En la comprobación real el servicio de distritos respondió con 21 polígonos y el inventario de AEMET mostró respuestas intermitentes. Las pruebas del cliente HTTP verifican también que los mensajes no exponen credenciales.

**Comprobación del fallo comunicado:** Ocho pruebas unitarias del cliente aprobadas. La cartografía respondió con 21 distritos; la API de AEMET respondió a solicitudes de inventario, pero la descarga posterior de su contenido agotó también 120 segundos. Se detuvo la verificación sin publicar un catálogo incompleto. No se afirma que el problema externo esté resuelto. Se añadió una presentación de avance por fases en `reports/presentacion_proyecto.pptx`, con nueve diapositivas y notas, contrastada con los artefactos locales.

**Recuperación de 01.1:** Conservar inmediatamente datos y metadatos en caché local por consulta, para reutilizar el inventario si falla la transferencia posterior. La caché solo se publica como catálogo cuando se completan las comprobaciones. Una prueba adicional cubre la interrupción en metadatos y la recuperación sin repetir los datos.

**Corrección y resultado de 01.1:** El inventario real usa también longitudes DDMMSSW (seis dígitos), además de DDDMMSSW. El parser anterior rechazaba las de seis; se corrige y se añade regresión. Reutilizar un inventario válido en caché para la selección aun cuando falten sus metadatos descriptivos, igual que con un inventario local explícito, registrándolo como `pendientes`. No relajar los metadatos de los diarios. Se conservó urllib para cartografía y se utilizó HTTPSConnection del ejemplo oficial para AEMET; los tiempos de espera externos pueden persistir.

**Verificación real:** 926 estaciones de inventario, 921 fuera del municipio y cinco dentro de los distritos 3, 8, 9, 10 y 21. Catálogo 01.1 publicado y once pruebas unitarias aprobadas. Los históricos diarios todavía no se han descargado completos y no se han entrenado modelos AEMET.

**Corrección de recuperación de 01.2:** Activar la caché de componentes por consulta también en los diarios. El flujo anterior solo guardaba el bloque después de completar metadatos y perdía los datos de una transferencia ya finalizada si fallaba el paso siguiente. Conservar datos de cada consulta antes de pedir metadatos, compartir descripciones únicamente para el mismo enlace exacto y exigir una descripción `campos` no vacía. No publicar un bloque diario con metadatos ausentes o respuestas de error. Trece pruebas unitarias aprobadas, incluida recuperación entre intentos y reutilización en el siguiente mes.

**Límite de la comprobación real:** La petición de enero de 2019 agotó cuatro intentos de 12 segundos antes de recibir el producto. No se completó ni se publicó ningún bloque real de diarios. La corrección está validada con pruebas sintéticas, pero no resuelve la indisponibilidad o lentitud externa de AEMET. Los datos del intento previo comunicado no se habían conservado porque el cliente anterior no activaba esta caché en 01.2.

### DEC-013 — Panel horario AEMET de los cinco distritos con mediciones

El 24 de noviembre de 2026 se incorporó el paso 02.2. Lee las etiquetas horarias del panel 02 y los diarios agregados de 02.1. Selecciona los códigos 3, 8, 9, 10 y 21 y conserva todas sus horas durante la cobertura de accidentes, incluso cuando una estación deja de informar. Las horas sin registro de accidente se etiquetan con cero.

Se adopta la fecha local como límite de la extensión anterior y posterior al mediodía. Cada hora física de esa fecha recibe el mismo resumen AEMET, también en los días de 23 o 25 horas de Europe/Madrid. La lluvia mantiene su periodo de 07 a 07. El experimento es retrospectivo y los valores repetidos conservan su significado diario.

El escalado usa la media y la desviación poblacional de las horas con valor observado entre 2019 y 2024, ponderando cada hora de entrenamiento por igual. Un dato ausente conserva su nulo original y recibe la media en la copia escalada con un indicador de ausencia. Los códigos de distrito y calendario son categóricos. La partición utiliza 2025 para validación y 2026 para reserva.

En la ejecución con los datos locales se obtuvieron 335.995 casillas únicas, 31.568 positivas, 304.427 negativas y 34.393 accidentes registrados. De las 14.017 casillas con las doce magnitudes ausentes, 13.801 corresponden a Moncloa-Aravaca. Las copias escaladas de las doce variables cuentan con observaciones en el periodo de ajuste.

### DEC-014 — Imputación en la misma columna y modelos por estación AEMET

El equipo aclara que 02.2 debe entregar valores numéricos completos en sus unidades originales y que el escalado corresponde al modelo. Esta decisión sustituye el diseño de columnas escaladas e indicadores de DEC-013. El resultado vigente es `02.2-aemet_horario_limpio`. Se completa cada magnitud en su columna con la media de las horas observadas de entrenamiento de los cinco distritos. Las fuentes diarias y el informe de cobertura permiten auditar las ausencias.

La comparación 03.1 usa el indicativo de estación como categoría. El catálogo actual asigna exactamente una estación a cada distrito del estudio. La regresión base utiliza únicamente ese indicativo. Se comparan una regresión con meteorología sola y dos modelos con estación y meteorología (regresión logística y bosque aleatorio). Cada pipeline meteorológico ajusta su escalador con los seis años de 2019 a 2024. Se usa la misma muestra, etiqueta y umbral para evaluar los cuatro modelos en 2025. Los experimentos meteorológicos utilizan los diarios observados retrospectivamente.

La verificación de la tabla compacta contrastó sus 335.995 claves y etiquetas con las del panel anterior y cada magnitud con los valores originales y las doce medias de entrenamiento. Las 18 columnas del producto real están completas.

Los cuatro pipelines se entrenaron con 263.040 horas y se recargaron para evaluar las mismas 43.800 horas de 2025. PR-AUC fue 0,121844 para estación, 0,117371 para meteorología, 0,125484 para estación y meteorología con regresión y 0,105046 para el bosque. El bosque emitió alertas en todas las horas al umbral común de 0,09065.

### DEC-015 — Fases por uso de meteorología y comparación actualizable

La fase 03 agrupa la referencia histórica y los modelos base. Se separa la regresión AEMET por estación en 03.1 y los árboles municipales de calendario RF_A y GBT_A pasan a 03.2 y 03.3. Estos árboles toman sus referencias de 03 y pueden entrenarse antes de 04. El streaming usa GBT_A de 03.3 y admite el artefacto anterior cuando solo existe en 04.4-gbt_a.

La fase 04 utiliza meteorología. El Ayuntamiento ocupa 04.1, 04.3 y 04.5. AEMET ocupa 04.2 (regresión con clima), 04.4 (regresión con estación y clima) y 04.6 (bosque con estación y clima). Cada comando AEMET publica el entrenamiento elegido en una ruta propia.

La tabla en `reports/comparacion_entrenamientos.csv` importa también el informe conjunto AEMET y los modelos municipales ya publicados con la numeración anterior. La clave de actualización es modelo, ruta de panel y año de validación. Se conserva la evaluación más reciente según la fecha del archivo de métricas. Se incluyen horas evaluadas y positivas, umbral y procedencia para distinguir coberturas. Los candidatos internos y las referencias copiadas en otros JSON no generan entrenamientos adicionales.

### DEC-016 — Ramas por fuente y salidas CSV homogéneas

El 25 de noviembre de 2026 el equipo solicita adaptar el código a la reorganización local. Los productos de preparación y entrenamiento quedan en `data/processed/train/ayuntamiento/` y `data/processed/train/aemet/`. La demostración utiliza `data/processed/streaming/ayuntamiento/`. Las rutas compartidas se declaran en `src/project_paths.py`.

La numeración 01 prepara fuentes, 02 construye paneles, 03 entrena referencias sin meteorología, 04 incorpora meteorología y 05 reproduce históricos. Los nombres de los scripts municipales explicitan ayuntamiento, algoritmo y calendario o meteorología. El inventario AEMET se ejecuta como 01.2 antes de la descarga 01.3. La integración diaria es 02.2 y el panel horario es 02.3. La guía recoge los comandos vigentes. La carpeta diaria existente con espacio inicial se admite como entrada cuando falta la carpeta canónica, sin mover sus datos.

Cada tabla de preparación o evaluación guardada en Parquet publica también un CSV. Todos los entrenamientos publican predicciones de 2025 y métricas en CSV, además del informe JSON y el modelo recargable. Los CSV usan UTF-8, cabecera y separador `;`. Los informes anidados se representan con columnas campo y valor. Las horas incluyen offset de Europe/Madrid. Los modelos Spark, checkpoints y respuestas originales de la fuente conservan sus formatos técnicos. La reproducción publica CSV por hora y CSV de sus informes de estado y evaluación, manteniendo la comprobación idempotente de cada lote.

La ejecución real de 02.3 con las entradas reorganizadas conserva 335.995 horas, 31.568 positivas y 304.427 negativas, y publica el panel y el informe de calidad en los formatos acordados. Los valores y la metodología de modelado se conservan en esta adaptación.

La validación final pasó 32 pruebas con datos sintéticos, incluyendo recarga de modelos, CSV de predicciones y métricas, representación de ambas horas del cambio de otoño, reanudación del streaming e idempotencia. Los 17 comandos de fase responden a `--help`. La carga por archivo en `script_modules.py` corrige la interpretación del punto de las subfases como separador de paquetes. Se completaron los CSV de calidad, cobertura y meteorología diaria que faltaban junto a los resultados locales existentes. La tabla comparativa conserva los resultados históricos y cada entrenamiento posterior añade sus artefactos en las rutas nuevas.

### DEC-017 — Fase 03 numerada desde 03.1 e identificación de fuente

El 25 de noviembre de 2026 el equipo pide iniciar la fase 03 en 03.1 e identificar la fuente en cada nombre. La secuencia vigente es 03.1 para la regresión de calendario del Ayuntamiento, 03.2 para la regresión por estación AEMET, 03.3 para Random Forest de calendario del Ayuntamiento y 03.4 para GBT de calendario del Ayuntamiento. Los scripts y sus directorios de salida indican la fuente. La carga entre scripts utiliza el nombre del archivo con su subfase.

Se actualizan imports, referencias de las fases 04 y 05, pruebas, comandos de la guía y códigos de fase en la tabla comparativa. Los registros históricos conservan las rutas de los artefactos con los que se calcularon. La demostración busca el GBT municipal de 03.4. Los directorios de entrenamiento continúan divididos por Ayuntamiento y AEMET dentro de processed/train.

Tras la renumeración, los 17 comandos de fase respondieron a --help y pasaron las 32 pruebas sintéticas, incluidas las referencias entre modelos y el recorrido con recuperación de streaming.

### DEC-018 — Años completos AEMET y reconstrucción horaria de lluvia

El equipo solicita todas las horas de todos los días de 2019–2026 para los distritos AEMET, conservando campos de las fuentes y únicamente las claves temporales y geográficas que necesita la cuadrícula. Esta decisión sustituye el panel compacto imputado de DEC-014. El producto vigente es `data/processed/train/aemet/02.3-aemet_horario/`. Sus entradas son los diarios originales y el catálogo de estaciones. La selección distrital se obtiene del catálogo, sin una lista fija codificada.

La fuente local incluye pintMax y horaPIntMax. Sus metadatos definen intensidad máxima en mm/h y hora UTC. Se sitúa el pico en la franja que contiene esa hora. El equipo confirma la reconstrucción 50 % en la franja anterior, 100 % en la central y 50 % en la posterior. Confirma también lluvia cero cuando falta una hora concreta o figura Varias. Se usa cero fuera de los episodios y en fechas sin observación. La intensidad negativa que representa precipitación inapreciable no genera un pico positivo. Los episodios pueden cruzar medianoche y el cambio horario; en solapes se usa el máximo.

prec conserva el total diario de 07 a 07 y sol la insolación diaria. Los demás campos se repiten como contexto diario de la fecha local con sus valores y códigos originales, sin imputación en el dataset. El informe externo identifica la reconstrucción, los ceros supuestos y las ausencias. No se añade una columna de tiempo soleado. El nuevo panel contiene 350.640 filas y 70.128 horas por distrito para los cinco distritos actuales. Conserva días de 23 y 25 horas con offset Europe/Madrid.

Las etiquetas de accidente se incorporan internamente al entrenar desde el panel municipal y su cobertura conocida. La generación de fechas completas de 2026 no extiende la disponibilidad de accidentes ni meteorología real. Los modelos usan los campos originales, convierten códigos especiales en ausencias numéricas y ajustan su imputación y escalado exclusivamente con entrenamiento de 2019–2024. Las métricas históricas del panel anterior corresponden a otra preparación y requieren un nuevo entrenamiento para evaluar este cambio.

Validación realizada con 36 pruebas sintéticas aprobadas. Una ejecución adicional de la prueba de los cuatro modelos AEMET verificó la unión interna de etiquetas y la imputación de códigos especiales exclusivamente dentro del pipeline. Se comprobó el CSV real con 350.640 filas, desde 2019-01-01T00:00:00+01:00 hasta 2026-12-31T23:00:00+01:00. Hay 7.160 franjas con intensidad reconstruida positiva y 343.480 con cero asumido o sin episodio. No se han recalculado las métricas de los modelos reales con esta nueva preparación.

### DEC-019 — Inventario de registros y estados meteorológicos en el EDA

El equipo solicita conocer la unidad de cada registro y los recuentos de lluvia, sol y valores sin identificar. El EDA incorpora un inventario agregado por dataset y exporta los mismos recuentos en resumen_datasets.csv y resumen_datasets.json. Se calcula directamente sobre los CSV locales por bloques, sin exportar registros personales.

La precipitación distingue valor positivo o traza Ip, cero identificado y valor sin identificar. Acum, valores negativos y ausencias permanecen sin identificar cuando no hay evidencia positiva. El panel horario AEMET se contabiliza con su reconstrucción y los ceros supuestos aprobados en DEC-018. El campo solar se contabiliza de forma independiente mediante radiación municipal e insolación diaria AEMET. La insolación diaria repetida describe el contexto del día y las categorías de sol y lluvia pueden coincidir. Las fuentes municipales originales se cuentan con su propia unidad y quedan sin clasificación meteorológica por fila en esta tabla.

La generación real concilia los 151.716 accidentes consolidados menos cuatro sin distrito con los 151.712 accidentes del panel municipal. Se verifican las sumas de categorías por dataset y cuatro pruebas pequeñas cubren códigos especiales, trazas, acumulados, ausencias solares y renderizado de los recuentos.

### DEC-020 — EDA separados por fuente y retirada de código redundante

El equipo pide un EDA independiente para Ayuntamiento y otro para AEMET y autoriza retirar los scripts sin uso. Se inventariaron imports, comandos documentados y rutas antes de la limpieza. La entrada anterior src/eda.py pasa a src/eda_ayuntamiento.py y se añade src/eda_aemet.py. Cada comando publica eda.html, resumen_datasets.csv y resumen_datasets.json en reports/eda/ayuntamiento o reports/eda/aemet. El inventario municipal contiene cuatro datasets y el AEMET cinco. Las notas de clasificación se presentan únicamente para la fuente correspondiente.

Se retira src/descarga.py, descargador alternativo sin imports ni comandos documentados y reemplazado funcionalmente por 01.3-download_aemet_daily.py. Se retira tests/model_scripts.py y sus usuarios pasan al cargador existente src/script_modules.py. Se retira la entrada antigua del EDA conjunto después de generar la nueva entrada municipal. Los módulos de transformación, métricas, exportación, carga y rutas tienen usos activos desde los comandos manuales y se mantienen como código compartido.

La generación de los dos EDA se comprobó con los CSV locales. El informe municipal muestra sus análisis temporales, distritales, meteorológicos y de etiqueta. El AEMET muestra los diarios originales, temperatura mensual, precipitación diaria, reconstrucción horaria por año, distrito y hora, ausencias por campo y accidentes del producto diario AEMET. Se verificaron los resúmenes y la ausencia del nombre de la otra fuente en cada HTML. Cinco pruebas del EDA aprobaron, incluida la separación de fuentes.

La comprobación final pasó las 41 pruebas de la suite y los 17 comandos de fase respondieron correctamente a --help tras la retirada del cargador duplicado. Los dos informes HTML y sus resúmenes se generaron correctamente con los datos locales.

### DEC-021 — Posición del podio en la comparación de modelos

El 26 de noviembre de 2026 el equipo solicita explicar las dos filas de 03.1 y añadir la posición de mejor a peor. 03.1 calcula la referencia de frecuencia histórica por distrito, hora y día de la semana y la regresión logística de distrito y calendario; ambos resultados se evalúan sobre las mismas horas de 2025.

La tabla incorpora posicion como primera columna y se publica ordenada por PR-AUC descendente y Brier ascendente para desempatar. Si ambas métricas coinciden se comparte posición. Cada actualización recalcula el orden completo, incluidas las filas anteriores del CSV. El podio global mantiene la procedencia y los tamaños de muestra para interpretar la cobertura distinta de Ayuntamiento y AEMET. Se regeneró la tabla de once resultados y aprobaron cuatro pruebas, incluida la actualización del podio y los empates.

### DEC-022 — Versionado de las fuentes locales AEMET

El 26 de noviembre de 2026 el equipo solicita subir data/aemet al repositorio. Se retira su exclusión de .gitignore y se incorpora la instantánea local con 297 archivos de fuentes, catálogos, cachés y metadatos, unos 20 MB. El archivo mayor ocupa menos de 2 MB y se utiliza Git ordinario. La revisión de los archivos CSV, JSON y TXT no detectó credenciales incrustadas. El alcance acordado de la subida es la carpeta AEMET y los ajustes de configuración y documentación asociados.

### DEC-023 — Integrar los modelos de recuento en la estructura por fases

**Fecha:** 29 de noviembre de 2026.

**Contexto:** En otra rama se habían entrenado modelos que predicen el número de accidentes por distrito y día y por distrito y hora, con meteorología municipal y AEMET, fuera de la estructura de scripts numerados y con su propia preparación de accidentes.

**Decisión:** Reescribirlos como pasos 03.5, 03.6 y 04.7–04.10 con el formato de este archivo de instrucciones y sobre el panel `02-panel_distrito_hora`, sin modificar ni retirar ningún paso existente. El código compartido está en `count_calendar.py`, `count_panels.py`, `count_weather.py`, `count_training.py` y `count_experiments.py`. Se conservan del experimento original los cinco modelos y sus rejillas (regresión lineal, GLM de Poisson, árbol, random forest y GBT), las tres referencias, el historial de recuentos, los festivos de Madrid y la exclusión del periodo COVID (marzo de 2020 a junio de 2021) del entrenamiento.

**Motivo:** Que recuentos y clasificadores usen los mismos accidentes, horas y años, y que el equipo pueda auditarlos con el mismo estilo.

**Consecuencias:** Los periodos pasan a 2019–2024 / 2025 / 2026 también en los modelos diarios, que antes entrenaban hasta agosto de 2025. Sus cifras anteriores no son directamente comparables con las nuevas. La meteorología AEMET procede ahora de la salida del paso 02.2 (media de los distritos con estación) en lugar de una descarga propia.

### DEC-024 — Comparar recuentos y clasificadores con la misma métrica

**Fecha:** 29 de noviembre de 2026.

**Decisión:** En los pasos horarios con los 21 distritos, convertir la tasa predicha λ en P(≥1 accidente) = 1 − e^(−λ), aplicar el umbral de prevalencia 2019–2024 del paso 03.1 y evaluar con `baseline_metrics.evaluate`. Registrar los cinco modelos de cada paso en la tabla comparativa como `LR|GLM|DT|RF|GBT_CONTEO_<variante>`, con A sin meteorología, B y C municipal de la misma hora o la anterior, y D y E AEMET del mismo día o el anterior. `training_comparison.py` reconoce estos nombres y el campo `modelos_conteo`, y omite los informes diarios o de un solo distrito.

**Motivo:** Decidir con datos qué enfoque predice mejor en las mismas casillas de 2025. Un distrito-día casi siempre tiene algún accidente, y un solo distrito evalúa otra población, así que su PR-AUC no es comparable con el podio.

**Consecuencias:** La conversión supone que los accidentes de una hora siguen una Poisson de media λ. La selección interna de cada paso de recuento sigue usando su propia métrica (devianza de Poisson en horas, MAE distrito-día en días), no PR-AUC.

### DEC-025 — Meteorología de los recuentos horarios por estación más cercana

**Fecha:** 29 de noviembre de 2026.

**Decisión:** En 04.9, asignar a cada distrito, para cada magnitud, las tres estaciones municipales más cercanas a la mediana de las coordenadas de sus accidentes de 2019–2024, y tomar en cada hora el valor de la más cercana con dato válido. La hora anterior se obtiene con un retardo sobre el instante absoluto del panel. Las dos horas repetidas de octubre reciben la misma medición.

**Motivo:** En el panel 02.1 solo los distritos con estación propia tienen meteorología (la precipitación falta en el 65 % de las filas). La estación más cercana cubre los 21 distritos.

**Consecuencias:** Los valores son de una estación cercana, no del distrito. Las horas sin ninguna de las tres estaciones quedan imputadas y marcadas con `meteo_disponible = 0`.

### DEC-026 — Resultados de la primera ejecución de los recuentos

**Fecha:** 29 de noviembre de 2026.

**Contexto:** Ejecución local de 03.5, 03.6, 04.7, 04.8 y 04.9 (desfases 0 y 1) y de 04.10, con los 21 distritos y con el distrito 13 (Puente de Vallecas), sobre el panel 02.1. En todos los pasos el GLM de Poisson fue el mejor modelo en validación.

**Resultado:** En la tabla comparativa (183.960 horas de 2025, mismo umbral), GLM_CONTEO_B obtiene PR-AUC 0,2024 y Brier 0,09125, y GLM_CONTEO_A 0,2018 y 0,09127, frente a 0,1985 y 0,09161 de GBT_B. La ventaja procede probablemente del historial reciente de recuentos, que los clasificadores no usan. En recuento diario de ciudad en 2026, el error medio del GLM es 7,53 accidentes al día sin meteorología, 7,15 con la municipal del mismo día y 7,61 con la del día anterior (referencia de 28 días: 10,93). Sumando las predicciones horarias, el GLM horario baja a 6,63 sin meteorología y 6,54 con la de la misma hora. En el distrito 13 la meteorología apenas cambia el resultado (1,56–1,58 accidentes al día de error, referencia 1,67).

**Consecuencias:** Las diferencias del podio son pequeñas y no tienen intervalos de confianza. La meteorología de la misma hora o día es retrospectiva. Usar un modelo de recuento en el paso 05 exigiría mantener el historial de recuentos en el flujo, y queda pendiente de decisión del equipo. Las suites se ejecutaron con PySpark 4.2.0, no con la versión 3.5.7 de requirements.txt: 51 de 53 pruebas pasan; las dos que fallan comparan rutas temporales `/var` y `/private/var` de macOS y fallan igual sin estos cambios.
