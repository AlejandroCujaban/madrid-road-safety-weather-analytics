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

### DEC-027 — Poisson A e historial anterior en Structured Streaming

**Fecha:** 1 de diciembre de 2026.

**Petición:** El equipo solicita utilizar Poisson en la demostración y ajustar la presentación.

**Decisión:** El paso 05 utiliza por defecto `GLM_CONTEO_A`, Poisson horario del paso 03.6 sin meteorología contemporánea. B tiene mayor PR-AUC en 2025, pero usa mediciones de la hora objetivo. Se mantiene la elección por validación de 2025 y no por los resultados del día reproducido de 2026. `--modelo gbt` conserva el comportamiento y los manifiestos anteriores; los nuevos checkpoints Poisson son independientes, con manifiesto versión 3.

**Historial:** Congelar 35 días físicos anteriores al comienzo del día y verificar su integridad con SHA-256. Cada predicción incorpora únicamente esa semilla y cierres publicados de instantes anteriores. Se replican las siete features de `hourly_history`, incluido el promedio de 28 observaciones de la misma hora local. Se conserva `historial_hasta` en las salidas y se convierte λ en P(≥1) = 1 − exp(−λ), con el umbral original. Se asume que los recuentos anteriores están disponibles al cerrar la hora; un despliegue real necesitaría revisar sus retrasos de publicación.

**Artefacto:** Al faltar el modelo en la copia local, se añade `--solo-poisson` a los experimentos de recuento para reproducir únicamente esa familia con su rejilla original (regParam 0 y 0,01), sin entrenar los cuatro algoritmos restantes. No cambia la preparación, los cortes, el criterio de selección ni el comportamiento de los comandos sin esa opción. El entrenamiento con PySpark 3.5.7 reproduce PR-AUC 2025 0,2018007880 y Brier 0,0912731118.

**Verificación real:** `data/processed/streaming/presentacion_poisson/`, 15 de marzo de 2026: parada tras dos horas, recuperación en otro proceso, 24 horas completas, 504 casillas, 46 accidentes y cero diferencias batch. Matriz TP 22, FP 166, TN 294 y FN 22; precision 11,70 %, recall 50,00 %, PR-AUC 0,14620 y Brier 0,07846. GBT conserva en ese día PR-AUC 0,15437 y Brier 0,07823: la ventaja de Poisson en validación no garantiza mejorar todas las métricas de una jornada. Se conservan las salidas GBT y se muestran ambos alcances en las notas de la presentación.

**Pruebas nuevas:** Equivalencia de features batch/online en los dos cambios de hora, exclusión de cierres presentes y futuros, rechazo del experimento meteorológico retrospectivo y recuperación de consultas con modelo Poisson real y rechazo de semilla alterada.

**Suite completa:** 57 pruebas aprobadas el 1 de diciembre de 2026 con PySpark 3.5.7 y Java 11, además de la ejecución y conciliación real descritas.

### DEC-028 — Dashboard local por etapas: exploración temporal

**Fecha:** 3 de diciembre de 2026.

**Decisión:** El equipo acepta una primera entrega local en Plotly Dash con filtros de fechas y distritos, indicadores y evolución semanal, mensual o anual. Las siguientes etapas se revisarán por separado antes de incorporar mapas, meteorología, modelos y streaming.

**Implementación:** Reutilizar las reglas de calendario, etiquetas y cobertura del EDA municipal para generar un agregado diario por distrito. Dash consulta este agregado sin iniciar Spark en los callbacks. Conservar ceros registrados, ausencias meteorológicas y horas físicas de los cambios de hora. La cobertura significa al menos una variable con medición, no disponibilidad de todas las variables. Las semanas empiezan en lunes y los extremos pueden ser parciales.

**Verificación:** El agregado reproduce 1.411.179 franjas y 151.712 accidentes del panel; nueve pruebas de dashboard y EDA aprobadas. La aplicación y el callback responden mediante el cliente HTTP de Flask. Revisión visual en navegador pendiente. Se añade Dash como dependencia; no se alteran las transformaciones, modelos ni salidas previas.

### DEC-029 — Paleta del dashboard

**Fecha:** 3 de diciembre de 2026.

**Decisión:** Usar la paleta solicitada por el equipo: `#1E67C2`, `#202E92`, `#23157B`, `#2F0360` y `#37003A`. Incorporar naranja `#F28C28` como acento en los puntos de la serie y detalles de interfaz, manteniendo fondos claros. La serie temporal conserva una sola línea azul; la paleta completa queda configurada para gráficos con varias series. Los colores no cambian los datos ni representan niveles de riesgo.

### DEC-030 — Modo oscuro seleccionable

**Fecha:** 3 de diciembre de 2026.

**Decisión:** Incorporar modo oscuro como apariencia inicial y un selector claro/oscuro cuya elección se conserva en el navegador. Adaptar superficies, controles, calendario y gráfico Plotly, manteniendo la paleta azul/violeta y el naranja de acento. El cambio de tema conserva los filtros y los valores representados.

### DEC-031 — Mapas históricos y acumulación diaria

**Fecha:** 3 de diciembre de 2026.

**Decisión:** Implementar la segunda etapa acordada con mapa de concentración y mapa de acumulación histórica diaria. Reutilizar cartografía oficial local enlazada por código, sin servicios externos ni exposición de expedientes. Preparar una tabla SQLite de recuentos horarios y consultarla por parámetros; Dash no inicia Spark ni carga el panel completo en los callbacks. Se mantienen los artefactos anteriores.

**Interacción:** El mapa de concentración comparte periodo y distritos con la primera vista e incorpora filtros de día de semana y hora local. El de acumulación usa un día completo independiente y los 21 distritos, con reproducción, pausa, reinicio y deslizador. La escala azul/violeta se conserva para concentración; naranja/rojo para acumulación, como exige la hoja de ruta. La escala del acumulado se mantiene fija dentro de un día. Cada hora física tiene su propio paso y las repetidas muestran su offset. Casillas ausentes no se imputan como cero. Esta entrega no consume las salidas del streaming: esa integración corresponde a la quinta etapa.

**Verificación:** Ocho pruebas aprobadas de dashboard y mapas, incluidos filtros SQL, ceros frente a exclusiones, acumulación, controles y cambios de hora. Base local: 1.411.179 casillas y 151.712 accidentes. Los acumulados finales reproducen 53 accidentes en 23 horas (30/03/2025), 73 en 25 horas (26/10/2025) y 46 en 24 horas (15/03/2026). Callback diario HTTP 200. Validación visual en navegador pendiente.

### DEC-032 — Separación física de data, backend y frontend

**Fecha:** 3 de diciembre de 2026.

**Autorización:** El equipo pide reorganizar físicamente las carpetas y actualizar las referencias tras revisar el plan de arquitectura.

**Inventario y movimientos:** 53 módulos y scripts Python pasan de `src/` a `src/backend/`; `dashboard.py`, `dashboard_maps.py` y `assets/dashboard.css` pasan a `src/frontend/`. Se conservan todos los archivos y cambios locales. Los scripts numerados y su cargador permanecen juntos. No se mueven fuentes, productos preparados, modelos, checkpoints, informes ni documentación existente.

**Referencias:** Se actualizan las rutas a la raíz calculadas con `__file__`, los enlaces y comandos vigentes del README y de la guía y roadmap, y la prueba AEMET que carga scripts mediante ruta. Los imports internos del backend permanecen válidos. El frontend importa el backend con `PYTHONPATH=src/backend`; las pruebas añaden ambas carpetas. Los callbacks de presentación siguen en Dash y consultan las funciones del backend sin añadir otra API. Se conservan las entradas históricas de esta bitácora.

**Verificación inicial:** Dieciocho pruebas de dashboard, mapas, EDA y tabla comparativa aprobadas, y 24 entradas responden a `--help`. La primera ejecución completa dentro del aislamiento no puede iniciar Spark por permisos de sockets; se repite fuera del aislamiento para distinguir problemas ambientales de regresiones. No hay un workflow activo de GitHub Actions.

**Verificación final de DEC-032:** La suite completa finalizó con **66 pruebas aprobadas** en 112 segundos, usando PySpark 3.5.7 y Java 11 fuera del aislamiento. Dashboard, layout y CSS respondieron HTTP 200 desde las carpetas nuevas. Las 24 entradas verificadas responden a `--help`. Los datos, modelos y checkpoints existentes mantienen sus ubicaciones; no se reentrenaron modelos reales ni se regeneraron las fuentes. La inspección visual en navegador continúa pendiente.

### DEC-033 — Continuación de los controles históricos de la etapa 2

**Fecha:** 3 de diciembre de 2026.

**Implementación:** Al retomar la segunda fase, sustituir los fotogramas internos de Plotly por controles propios de Dash: fecha, deslizador, reloj, reproducción, pausa y reinicio. El estado muestra fecha, hora con offset, paso, accidentes de esa hora y acumulados. El backend prepara únicamente las 23–25 horas y 21 distritos del día elegido una vez; los pasos posteriores usan ese resultado pequeño. Al cambiar de fecha se reinicia en pausa y el reloj se detiene al terminar. Mantener el zoom, los temas y los marcos. La escala del día permanece fija.

**Alcance:** No se confirma como resuelto el problema visual anterior solo por pruebas HTTP. Los errores de lectura y las casillas ausentes se muestran sin inventar ceros. La versión histórica continúa separada de las salidas de Structured Streaming, cuya integración corresponde a la etapa 5.

**Verificación:** Dieciséis pruebas de dashboard, mapas y EDA aprobadas, con callbacks HTTP para carga, controles y mapa; casos de cambio de hora, datos ausentes y conservación de totales. Las consultas reales mantienen 53 accidentes en 23 horas (30/03/2025), 73 en 25 horas (26/10/2025) y 46 en 24 horas (15/03/2026). No se repite la suite Spark porque no cambia su código. Inspección visual local pendiente.

### DEC-034 — Arranque directo del dashboard tras la reorganización

**Fecha:** 3 de diciembre de 2026.

**Fallo reproducido:** Ejecutar `src/frontend/dashboard.py` sin `PYTHONPATH` falla con `ModuleNotFoundError: No module named 'dashboard_data'`. La reorganización dejó el arranque condicionado a una variable de entorno, poco práctico para ejecutarlo directamente desde PyCharm.

**Corrección:** Solo al ejecutar la entrada como script, resolver la carpeta hermana `backend` desde `__file__` y añadirla al camino de imports. No se modifica la lógica de datos ni se requiere cambiar el directorio de trabajo. Los comandos vigentes del README y de la guía dejan de exigir `PYTHONPATH` para arrancar la interfaz; las pruebas conservan su configuración de imports.

**Verificación:** Se añade una prueba de arranque `--help` desde otra carpeta y sin `PYTHONPATH`. Servidor real iniciado desde `/tmp`, sin esa variable: página, layout y CSS HTTP 200, consulta diaria HTTP 200 con 24 horas y 46 accidentes para 15/03/2026. El servidor temporal se cerró tras validar. La restricción de sockets del aislamiento se trató mediante la ejecución autorizada fuera de él; es un problema ambiental distinto del fallo de imports.

### DEC-035 — Etapa 3 del dashboard: calidad meteorológica y lluvia

**Fecha:** 3 de diciembre de 2026.

**Implementación:** Continuar el recorrido acordado con calidad de estaciones y comparación de precipitación. Preparar agregados independientes a partir de las fuentes meteorológicas originales y del panel distrito-hora, conservando el pipeline y artefactos existentes. Mostrar mapa de estaciones con límites oficiales, matriz estación × variable, ranking de incidencias y tabla de estados; usar los filtros superiores y un selector de magnitud. La calidad y la comparación tienen denominadores distintos, visibles en la interfaz.

**Reglas:** Calidad sobre casillas H01–H24 publicadas por fecha de origen; no extrapolar meses faltantes ni confundir una magnitud con un sensor físico. Conservar publicaciones originales repetidas en este perfil, sin reabrir la consolidación de accidentes. Estados exclusivos: ausente, no finito, no numérico, fuera de los límites de `weather_features.BOUNDS`, rechazado por bandera y válido. No añadir límites para dirección, presión o radiación. Variables sin registros quedan sin evaluación. La magnitud 80 queda fuera de las siete variables del panel.

**Lluvia:** El panel conserva todas sus franjas y se agrupa en precipitación positiva, cero, ausencia e inválida (negativa o superior a 300 mm); esta clasificación solo afecta a la vista. No se altera la meteorología usada por modelos existentes. Porcentaje = franjas positivas / franjas del grupo. Mediciones de la misma hora son retrospectivas y no demuestran causalidad.

**Verificación:** 21 pruebas de dashboard, meteorología, mapas y EDA aprobadas; callbacks nuevos HTTP 200 sobre agregados reales. Calidad: 5.712.936 casillas de las siete magnitudes, 5.617.570 válidas según la regla, 1.331 fuera de límites y 94.035 rechazadas por bandera. Los grupos de lluvia conservan 1.411.179 franjas, 151.712 accidentes y 138.954 positivas. Ausencias de archivos quedan fuera del denominador de calidad. La revisión visual en navegador permanece pendiente; no se reentrena ni se cambia Spark.

### DEC-036 — Disponibilidad por magnitud y estaciones mediante filtros

**Fecha:** 3 de diciembre de 2026.

**Petición:** El equipo prefiere separar la gráfica de disponibilidad por filtros que actualicen su contenido, en lugar de la matriz conjunta estación × variable.

**Cambio:** Sustituir la matriz por barras horizontales con un selector propio de magnitud y un selector múltiple de estaciones. Los filtros superiores de periodo y distrito se conservan. El mapa y el ranking mantienen su selector independiente. Las opciones de estaciones se ajustan al distrito y una selección vacía muestra ausencia de datos. Estaciones sin publicaciones permanecen sin porcentaje, sin imputar cero. El tooltip conserva el denominador publicado. No cambia la preparación, los límites de calidad ni los agregados.

**Verificación:** Se adaptan las pruebas de ausencia de registros y se comprueba por HTTP el cambio de serie al elegir otra magnitud, la selección vacía y la actualización de opciones al cambiar distrito. La revisión visual sigue pendiente.

### Revisión del mapa de estaciones — duplicación visual y selección pendiente

**Fecha:** 3 de diciembre de 2026.

**Incidencia:** El equipo advierte estaciones duplicadas y solicita limitar la vista a sus 21 estaciones iniciales, excluyendo AEMET. La comprobación de la implementación muestra que el catálogo empleado es exclusivamente `data/estaciones/estaciones-metereologicas.csv`, con 26 códigos y nombres distintos. La cartografía distrital compartida no es un catálogo de estaciones AEMET.

**Corrección comprobable:** La capa gris dibujaba también las estaciones con registros, ya representadas en color. Se separan ambas capas: gris solo sin registros y color solo con registros. El tooltip muestra el código municipal para distinguir instalaciones con nombres parecidos o coordenadas coincidentes. Los pares 112/113 y 114/115 comparten coordenadas en el catálogo, pero son códigos distintos y no se fusionan por suposición.

**Selección pendiente:** Se pide al equipo identificar si las 21 iniciales corresponden a las primeras 21 filas del catálogo o a una lista concreta. No se eliminan cinco estaciones arbitrariamente ni se modifica el catálogo original, el pipeline o las fuentes. La limitación a 21 queda pendiente de esa respuesta.

### DEC-037 — Limitar la calidad del dashboard a las 21 estaciones iniciales

**Fecha:** 3 de diciembre de 2026.

**Petición:** El usuario reitera que la disponibilidad debe mostrar 21 estaciones. Para concretar «las 21 iniciales», se aplica el orden original del catálogo municipal y se declara explícitamente la selección en `config/dashboard_stations.json`: códigos 4, 8, 16, 18, 24, 35, 36, 38, 39, 54, 56, 58, 59, 102, 103, 104, 106, 107, 108, 109 y 110.

**Efecto:** `station_catalog()` entrega esta misma selección a disponibilidad, mapa, ranking y tablas de calidad. Quedan fuera de esas vistas los códigos 111, 112, 113, 114 y 115. La selección es exclusiva de la interfaz: no se eliminan fuentes municipales, no se incorporan estaciones AEMET y no se cambia el panel, la comparación de lluvia ni los modelos. Los agregados existentes conservan el universo original; las vistas los filtran por los códigos configurados.

**Comprobación:** Se valida que haya exactamente 21 códigos únicos y conocidos, y se comprueba la respuesta HTTP del selector de disponibilidad. La corrección de las dos capas del mapa se conserva. No hace falta regenerar datos; basta reiniciar la aplicación y recargar la página.

**Comprobación de la instancia abierta:** El usuario seguía viendo 26 estaciones porque el proceso de Dash en PyCharm arrancó a las 21:10 y la selección se guardó a las 21:13. Se reinició únicamente ese proceso y se consultó su callback HTTP real en el puerto 8050, enviando incluso los 26 códigos antiguos. La respuesta devuelve «Precipitación (mm) · 21 estaciones seleccionadas» y excluye los códigos 111–115. No fue necesario volver a cambiar el filtro ni regenerar datos. La página abierta debe recargarse para recibir el estado nuevo.

### DEC-038 — Navegación por temáticas mediante pestañas

**Fecha:** 3 de diciembre de 2026.

**Petición:** Reducir el desplazamiento vertical y permitir navegar entre las temáticas del dashboard.

**Cambio:** Separar cinco pestañas principales: Resumen, Mapa por distrito, Acumulación diaria, Calidad meteorológica y Accidentes y lluvia. Dentro de calidad, separar Mapa de estaciones, Disponibilidad e Incidencias. Los filtros generales se mantienen arriba en un bloque desplegable; las tablas detalladas y las notas de interpretación también se pueden desplegar. La apariencia sigue siendo global.

**Conservación del estado:** Mantener los componentes montados y ocultar los paneles inactivos, de forma que el cambio de temática no reconstruye los selectores ni pierde sus valores. Al mostrar una pestaña se solicita el reajuste de tamaño de las gráficas. No se modifican fuentes, métricas, modelos, recuentos ni la selección de 21 estaciones.

**Validación:** 24 pruebas de dashboard, mapas, meteorología y EDA aprobadas, incluida la presencia de controles y gráficos sin identificadores duplicados y la visibilidad inicial de los paneles. Revisión visual completa en navegador pendiente.


### DEC-039 — Evolución temporal de incidencias en calidad meteorológica

**Fecha:** 4 de diciembre de 2026.

**Continuación implementada:** Incorporar a la pestaña Incidencias una gráfica semanal, mensual o anual sobre los agregados diarios existentes. Reutiliza periodo, distritos, magnitud del ranking y las 21 estaciones configuradas. No cambia fuentes, preparación, límites de plausibilidad ni modelos.

**Criterio técnico:** Sumar recuentos por estado y dividir por las publicaciones del mismo periodo. No promediar porcentajes de estaciones. Conservar huecos intermedios como no evaluables, sin interpolar ni imputar cero; mostrar recuentos en el tooltip y advertir sobre extremos parciales. La fecha es la fecha de origen de las casillas H01–H24.

**Validación:** 26 pruebas de dashboard, mapas, meteorología y EDA aprobadas; nuevas pruebas de ponderación, conservación por frecuencia, huecos y actualización HTTP. Revisión visual en navegador pendiente.


### DEC-040 — Filtros y fuentes de lectura contextuales

**Fecha:** 4 de diciembre de 2026.

**Petición:** Mostrar filtros generales solo donde tengan efecto y adecuar fuentes y criterios a la pestaña, gráfica u opción activa.

**Cambio:** Situar la navegación antes de los filtros. Ocultar periodo y distritos compartidos en Acumulación diaria, que dispone de fecha y reproducción propias; mostrar agrupación general únicamente en Resumen. Mantener el estado de selección del resumen dentro de su panel. Conservar controles montados y valores al navegar. Las notas de fuentes se incluyen en cada panel; calidad distingue mapa, disponibilidad e incidencias con sus denominadores y criterios específicos. Ajustar la etiqueta de magnitud según la subpestaña.

**Conservación:** No cambia preparación, datos, modelos, selección de estaciones ni cálculos. Las vistas que usan periodo y distrito siguen compartiendo sus valores.

**Validación:** 28 pruebas aprobadas de dashboard, mapas, meteorología y EDA. Comprobados por HTTP los estados de visibilidad de los filtros en las cinco pestañas y el contenido de fuentes por vista. Revisión visual pendiente.


### DEC-041 — Contenedores adaptables y reajuste de Plotly

**Fecha:** 4 de diciembre de 2026.

**Petición:** Corregir fallos de diseño al redimensionar la página o modificar la cantidad de datos.

**Implementación:** Permitir encoger columnas y envolver pestañas, textos y selecciones; limitar tablas con desplazamiento interno. Definir alturas adaptables para mapas y series y altura por número de estaciones en disponibilidad. Añadir ResizeObserver sobre los contenedores de gráficos, con solicitudes agrupadas por fotograma y comprobación de visibilidad, para responder también a cambios que no generan resize de ventana. Activar márgenes automáticos y leyendas horizontales en las figuras meteorológicas.

**Conservación:** Sin nuevas dependencias, cambios de datos, agregaciones ni modelos.

**Validación:** 28 pruebas de dashboard, mapas, meteorología y EDA aprobadas; sintaxis del recurso JavaScript comprobada con Node. La revisión visual responsive en navegador sigue pendiente; estas pruebas no verifican el renderizado real.


### DEC-042 — Evitar el colapso de gráficos al cambiar filtros

**Fecha:** 4 de diciembre de 2026.

**Incidencia reproducida:** Al actualizar la hora del mapa, el contenedor recibía `height:100%` en línea y se reducía a 4 px dentro de Loading, cuyo padre no tenía altura definida. El lienzo quedaba fuera de la tarjeta. Además, el mapa podía conservar dimensiones de otra vista tras actualizar datos.

**Corrección:** La altura adaptable CSS prevalece sobre ese porcentaje en línea. La variable CSS `--graph-height` permite seguir calculando la altura de disponibilidad por número de estaciones. El observador sincroniza dimensiones de Plotly tanto al redimensionar como después de `plotly_afterplot`; compara dimensiones antes de actualizar para evitar ciclos y omite paneles ocultos.

**Pruebas:** 28 pruebas Python aprobadas y prueba JavaScript reproducible con `node tests/test_dashboard_resize.cjs`, incluyendo cambio de figura sin resize, ocultar/mostrar y ausencia de ciclos. Verificación adicional en Chrome headless sobre los agregados reales, cambiando la hora de acumulación y la magnitud de calidad; la tarjeta conserva la altura tras las actualizaciones.

**Ajuste final:** Sincronizar también el tamaño del contenedor MapLibre cuando conserva el ancho anterior. Esta última corrección no se volvió a validar en navegador, por petición del usuario de limitar las comprobaciones.


### DEC-043 — Renovar capas de color y aclarar calidad meteorológica

**Fecha:** 4 de diciembre de 2026.

**Petición:** Corregir mapas cuyo relleno no cambia con filtros/reproducción, vaciar calidad cuando no hay datos y explicar estaciones e incidencias.

**Implementación:** Cambiar uid de las capas y datarevision con los valores representados, separando la revisión de cámara. Calidad devuelve una figura sin trazas con mensaje cuando no hay publicaciones evaluables. La tabla incorpora distrito y se añade explicación visible de los cinco estados de incidencia, precedencia, límites y denominador.

**Catálogo conservado:** Juan Carlos I (59) está asignada a Barajas en config/districts.json. Los códigos 114/115 de Arganzuela no forman parte de las 21 estaciones seleccionadas. No se altera el catálogo, fuentes, panel o modelos.

**Verificación acotada:** Pruebas de mapas y calidad, incluidas revisión de capas al avanzar horas, figura vacía y asignación del catálogo. No se repite la batería completa ni se verifica visualmente el cambio de colores en navegador en esta continuación.


### DEC-044 — Mapas de Madrid con vista fija

**Fecha:** 4 de diciembre de 2026.

**Petición:** Eliminar el zoom manual en los mapas de la ciudad y darles un tamaño suficiente para comparar distritos.

**Cambio:** Desactivar navegación por arrastre, rueda, doble clic, teclado y gestos táctiles en los mapas por distrito, acumulación y estaciones. Ocultar sus barras de herramientas, conservando tooltips y filtros. Calcular el encuadre con los límites de los polígonos y adaptarlo al tamaño del mapa para mostrar Madrid completo. No afecta al resto de gráficos ni a los datos.

**Comprobación acotada:** Sintaxis JavaScript y creación de figura con interacción desactivada y límites de Madrid. No se repite la batería completa ni la revisión en navegador.


### DEC-045 — Mapa blanco fuera de selección y retirada de rellenos anteriores

**Fecha:** 4 de diciembre de 2026.

**Petición:** Sin distritos seleccionados, mostrar Madrid blanco; colorear únicamente según accidentes de los filtros activos.

**Corrección:** Añadir una base distrital blanca con contornos, representar cero en blanco y ocultar la escala cuando no hay recuentos positivos. Sustituir el contenedor React del mapa al cambiar la revisión de sus recuentos: cambiar solo los identificadores de capa no había evitado que el cliente conservara rellenos anteriores. Aplicar la misma renovación a acumulación diaria para que reiniciar retire el color acumulado. Las consultas y agregaciones se conservan; no se imputan los distritos fuera de selección como datos cero.

**Verificación acotada:** Siete pruebas de mapas, incluida selección vacía después de una selección con accidentes, nueva clave del contenedor, base blanca y escala oculta. Sin nueva sesión de validación visual.


### DEC-046 — Relleno distrital explícito en cada paso de reproducción

**Fecha:** 4 de diciembre de 2026.

**Incidencia:** La captura muestra 67 acumulados en 2026-02-09, pero escala antigua hasta 7 y relleno uniforme. La consulta local del mismo día devuelve 67 accidentes y máximo distrital 9; los recuentos se actualizan, el dibujo mostrado no.

**Corrección:** Calcular en Python un color explícito por distrito según su acumulado y el máximo fijo diario. Publicar esos rellenos en las capas geográficas de la figura, dejando la traza de coropletas para tooltip y escala con relleno transparente. La renovación del contenedor se conserva. Cero o fuera de selección permanece blanco. No se alteran consultas, calendario ni acumulados. La misma función sirve al mapa filtrado.

**Verificación acotada:** Ocho pruebas de mapas aprobadas; prueba nueva verifica que el relleno explícito es blanco al inicio y cambia entre primera hora y fin del día. No se abre otra sesión de navegador.


### DEC-047 — Renovación exclusiva del mapa de calidad de estaciones

**Fecha:** 4 de diciembre de 2026.

**Petición:** Corregir la discrepancia de El Pardo entre mapa y disponibilidad sin modificar otras gráficas.

**Dato comprobado:** El agregado de temperatura para El Pardo (58), en el periodo completo local, contiene 64.920 casillas publicadas y 99,334566 % válidas. Las dos vistas consultan el mismo agregado; el mapa no debe mostrar esa estación como sin registros al aplicar los mismos filtros.

**Cambio acotado:** Sustituir solo el contenedor del mapa de estaciones mediante clave ligada a la revisión de sus datos, retirando los puntos y tooltips anteriores al cambiar magnitud, distritos o periodo. Añadir la magnitud al tooltip de estaciones con y sin registros. No cambiar Disponibilidad, ranking, lluvia, mapas distritales, preparación ni modelos.

**Verificación:** Dos pruebas específicas aprobadas: callback de calidad y secuencia precipitación → temperatura → selección vacía → temperatura. Se comprueba cambio de clave, porcentaje, eliminación de puntos y texto de magnitud. No se repite la batería completa ni revisión en navegador.


### DEC-048 — Conservar tamaño y encuadre al actualizar mapas

**Fecha:** 4 de diciembre de 2026.

**Petición:** Mantener el tamaño inicial de los mapas después de filtros o pasos de reproducción, sin modificar las otras funcionalidades.

**Cambio acotado:** Reservar la altura adaptable en los tres contenedores permanentes de mapas y hacer que su contenido renovado ocupe esa misma altura. Guardar centro y zoom iniciales por gráfico y reutilizarlos al recrear su lienzo, en lugar de recalcular el encuadre con cada actualización de datos. Solo un cambio real de dimensiones del contenedor permite adaptar de nuevo el encuadre para conservar el comportamiento responsive.

**Conservación:** Sin cambios en datos, colores, escalas, filtros o reproducción. No se modifican las figuras de disponibilidad, ranking, series o lluvia.

**Comprobación:** Sintaxis JavaScript y prueba existente de reajuste aprobadas. Sin batería completa ni revisión adicional en navegador.


### Corrección de DEC-048 — Altura explícita y espacio constante de escala

**Fecha:** 4 de diciembre de 2026.

**Incidencia persistente:** La regla de altura del gráfico seguía siendo porcentual dentro del contenido recreado por Dash. Además, el margen automático de Plotly podía reducir el área geográfica cuando aparecía la escala de color.

**Ajuste:** Dar al propio gráfico la misma altura explícita adaptable que al contenedor permanente, sin depender de envoltorios intermedios. Reservar un margen derecho constante de 100 px con autoexpand=False en los mapas de distritos y estaciones, tanto al inicio como al actualizar datos. Se conserva la cámara inicial, el color y la lógica de filtros/reproducción.

**Comprobación limitada:** Prueba de inicio/avance/final de reproducción con márgenes y dominio constantes, y prueba JavaScript de reajuste aprobadas. Sin verificación visual en navegador; no se afirma que estas pruebas demuestren el comportamiento visual completo.


### DEC-049 — Cámara compartida y lienzo persistente en reproducción

**Fecha:** 4 de diciembre de 2026.

**Petición:** Agrandar el mapa por distrito hasta igualarlo con acumulación y corregir la reducción que persiste al reproducir.

**Cambio:** Ambos mapas distritales comparten altura `clamp(28rem, 75vh, 42rem)` y cámara inicial para las mismas dimensiones. La cámara se comprueba después de cada redibujado aunque el tamaño no haya cambiado, corrigiendo el restablecimiento de zoom de Plotly. En acumulación se mantiene una clave constante del lienzo: las capas de relleno explícitas permiten actualizar los colores sin remontar el mapa en cada hora. Las otras gráficas y el mapa de estaciones mantienen sus dimensiones.

**Validación acotada:** Regresión JavaScript que simula zoom restablecido tras cambiar datos y comprueba restauración y cámara común; prueba de progresión del relleno aprobada. Sin revisión visual en navegador.


### Corrección de DEC-049 — Renovar el relleno en acumulación sin cambiar dimensiones

**Fecha:** 4 de diciembre de 2026.

**Regresión comunicada:** Mantener una clave fija del lienzo de acumulación volvió a impedir actualizar el relleno. El mapa por distrito funciona y no se modifica.

**Ajuste exclusivo:** Retirar la excepción de clave fija para daily-map, restaurando su renovación con la revisión de los datos. Mantener intactas las alturas ampliadas, márgenes y cámara compartida que corrigen el tamaño. No cambiar las demás gráficas.

**Verificación acotada:** Prueba específica de progresión del relleno, ahora también con claves distintas al inicio, primera hora y fin; prueba JavaScript de cámara restaurada y escala común aprobadas. Revisión visual pendiente.


### DEC-050 — Primera predicción interactiva del dashboard

**Fecha:** 4 de diciembre de 2026.

**Continuación solicitada:** El usuario confirma que las vistas actuales funcionan como desea y pide continuar el roadmap. Evolución temporal ya existe en Resumen; se actualiza su casilla y se desarrolla la etapa E, manteniendo las gráficas y mapas aceptados.

**Modelos elegidos para esta primera comparación:** Regresiones logísticas guardadas de calendario (03.1) y meteorología municipal (04.1), con las mismas variables de calendario y metodología de evaluación. No se sustituye ningún modelo ni se elige un ganador entre algoritmos. La referencia de frecuencias históricas no se presenta como regresión de calendario.

**Implementación:** Nueva pestaña con distrito, fecha, hora y las cuatro magnitudes de 04.1. Botón de consulta, probabilidades, diferencia en puntos porcentuales y campos imputados. Reutilizar sesión y pipelines mediante caché tras la primera petición, con bloqueo de consultas locales. Solo transform; ningún fit. Fuentes y resultados identifican el escenario meteorológico como retrospectivo de la misma hora.

**Calendario y ausencias:** Europe/Madrid, lunes=1; rechazar las horas inexistentes o repetidas porque la UI no selecciona ocurrencia. Reutilizar límites de weather_features.BOUNDS; ausencias permanecen nulas hasta la imputación entrenada y cero observado se conserva.

**Verificación:** Doce pruebas de formulario, calendario, navegación y callback aprobadas. Una inferencia real con los modelos locales para Centro, 2026-03-15 12:00, temperatura 15 °C, precipitación 0 mm, humedad 60 % y viento 2 m/s devuelve 0,1183624352 y 0,1085980350 (−0,9764400 pp). No se entrenó ni se modificaron datos/modelos. La nueva pestaña no se revisó visualmente en navegador; monitor de streaming y conexión B2 continúan pendientes.


### DEC-051 — Predicción contrastada con el registro histórico y enlace a acumulación

**Fecha:** 4 de diciembre de 2026.

**Petición:** Relacionar Acumulación diaria con Predicción para comprobar aciertos y sustituir las etiquetas de calendario/meteorología por nombres explicativos.

**Cambio:** Renombrar las dos tarjetas y consultar, después de emitir las probabilidades, el recuento histórico de la misma fecha, hora local y distrito en mapas.sqlite. Aplicar los umbrales guardados de 03.1/04.1 con la misma regla estricta `p > umbral`; mostrar decisión y coincidencia con la etiqueta de esa hora. No usar el acumulado diario como etiqueta ni convertir filas ausentes en cero.

**Navegación:** Añadir botón hacia la vista existente de Acumulación diaria, seleccionando la fecha del escenario efectivamente calculado y mostrando distrito y hora objetivo junto a los controles. No modificar colores, dimensiones ni procesamiento de reproducción. La comparación queda en Predicción. Sin resultado histórico, no emitir un acierto/fallo y desactivar el enlace.

**Interpretación:** Identificar entrenamiento, validación y evaluación final puntual según fecha. La meteorología es un escenario del usuario que puede diferir de la observada; la comparación es retrospectiva y no representa una medida global de rendimiento.

**Verificación:** Seis pruebas específicas aprobadas, incluyendo callback del formulario, cero observado frente a ausencia, hora frente a acumulado previo, umbral estricto y enlace al escenario. No se vuelve a iniciar Spark ni se repite la batería completa. Revisión visual pendiente.


### DEC-052 — Monitor conectado a publicaciones de Structured Streaming

**Fecha:** 4 de diciembre de 2026.

**Continuación:** Incorporar la etapa F del roadmap sin cambiar las vistas aceptadas.

**Lectura:** Nueva pestaña con consulta periódica de estado, predicciones y cierres de ejecuciones de 2026. El instante comprometido limita las publicaciones visibles: no se muestran etiquetas de cierres futuros. Tabla de última hora emitida y mapa de acumulados de la última hora cerrada. Escala del máximo observado, sin conocer el final del día. No se usan el panel batch ni las probabilidades del formulario interactivo para rellenar streaming.

**Control:** Iniciar y reiniciar crean ejecuciones Poisson nuevas bajo streaming/dashboard; reanudar usa manifiesto y checkpoint existentes. No eliminar resultados. Un único proceso propio por instancia, argumentos sin shell y registros separados de la salida que crea 05. Pausa cooperativa solo sobre procesos propios cuando se ha publicado el estado en curso después del arranque; no enviar señales durante el inicio de Spark ni a procesos externos. El script 05 conserva sus bloqueos y validación de identidad.

**Integración:** Temporizador activo únicamente en Streaming y controles de fecha propios. Las otras pestañas, colores y tamaños se conservan. Se marca B2 como implementado al disponer de la reproducción histórica y del mapa basado en salidas de streaming en su monitor; quedan pendientes la revisión visual del monitor y un arranque real nuevo desde su interfaz.

**Verificación:** Quince pruebas de monitor y aplicación aprobadas. Lectura real de presentacion_poisson: 504 cierres, 21 filas en la última hora y 46 accidentes en mapa, coincidentes con estado.json. Pruebas de control con Popen simulado; no se lanza otra reproducción Spark ni se repite la batería completa. La última comprobación acotada de seis pruebas del monitor también pasó tras reforzar la pausa durante el arranque.


### DEC-053 — Integrar la tabla útil y retirar el monitor duplicado

**Fecha:** 4 de diciembre de 2026.

**Petición:** El usuario observa llamadas continuas sin saber si terminó, rechaza duplicar Acumulación diaria/Predicción y valora la tabla de aciertos.

**Cambio:** Retirar la pestaña Streaming y su mapa/indicadores/controles de proceso visibles. Integrar un bloque desplegable de predicciones y aciertos bajo el mapa de Acumulación diaria. Filtrar ejecuciones por su fecha y mostrar las horas que corresponden al deslizador, no siempre la última hora del productor. Identificar las fechas con ejecuciones disponibles y el modelo de esas predicciones, distinto de las regresiones del formulario.

**Consultas:** Eliminar el Interval adicional. Consultar solo por cambios de selección, apertura de Acumulación diaria o actualización manual. Con el bloque cerrado o fuera de la pestaña no releer salidas. Mostrar Finalizada/Detenida/En curso/Iniciando y ausencia de consultas automáticas al terminar. Mantener la barrera temporal y los pendientes.

**Conservación:** Sin nuevos procesos Spark ni eliminación de datos, checkpoints o scripts. El mapa histórico mantiene fuente, dimensiones, color y controles; la tabla es un contraste separado de resultados de streaming. Las funciones de control del backend se conservan, pero ya no están conectadas a la interfaz. Una selección persistida de la pestaña retirada se redirige a Acumulación diaria.

**Verificación acotada:** Dieciséis pruebas de aplicación y streaming aprobadas, incluida selección de la hora del mapa, cierre futuro oculto, estado final explícito y ausencia de sondeo/arranque en callbacks. Sin nueva ejecución de Spark ni revisión visual.


### DEC-054 — Predicción de todas las horas de un distrito y día

**Fecha:** 4 de diciembre de 2026.

**Petición:** Implementar el día completo desde la misma pestaña Predicción, con contraste en Acumulación diaria.

**Implementación:** Botón diario independiente de la hora y meteorología manuales. Generar instantes físicos Europe/Madrid (23/24/25), transformar un lote por modelo y mantener la clave temporal. Calendario por defecto sin consultar clima; opción retrospectiva de mediciones horarias del panel guardado para el modelo meteorológico. No repetir un valor meteorológico manual en todas las horas. Reutilizar sesión/pipelines, sin fit ni alteración de artefactos.

**Contraste:** Consultar observaciones después de las probabilidades, con una lectura del agregado por distrito y fecha. Comparar por instante con los umbrales guardados; ausencia queda sin evaluar y cero sigue siendo un dato observado. Mostrar curva, decisiones y aciertos por hora. No calcular una probabilidad conjunta diaria con sumas o productos.

**Vinculación:** Guardar el resultado diario con la fecha y distrito calculados. La tabla bajo Acumulación diaria muestra estas probabilidades para la hora física del deslizador, sin volver a inferir; oculta el selector de otras ejecuciones mientras ese día está vinculado. El mapa y las otras vistas se conservan. La consulta horaria original sigue disponible.

**Verificación:** Veintiuna pruebas acotadas de predicción diaria, horaria y aplicación aprobadas. Comprobados DST, cardinalidad, ausencia/cero, consulta en lote sin meteorología futura, botón y enlace al mapa. Una consulta real de calendario para Centro, 2026-03-15, genera 24 filas; a las 12:00 coincide con la probabilidad individual 0,1183624352. Sin nueva inferencia real del modo meteorológico ni revisión visual.


### DEC-055 — Predicción multidistrito e histórico sin selector de ejecuciones

**Fecha:** 4 de diciembre de 2026.

**Petición:** Predecir un día para varios distritos, conservar la tabla como histórico para revisar fallos por hora y eliminar la consulta mediante selector, mostrando solo predicciones existentes del usuario.

**Cálculo:** Selector múltiple propio del día completo; el selector de distrito de la consulta horaria se conserva. Inferencia en un lote por modelo, usando claves distrito + instante en probabilidades, meteorología y observaciones. Límite máximo 21 × 25 casillas. Cero observado y medición/observación ausentes siguen separados. CLI admite varios códigos en --distrito.

**Histórico:** Guardar los días calculados en la sesión del navegador, fusionando por distrito-instante y actualizando una misma clave sin duplicarla. La tabla de Acumulación diaria acumula todas las horas hasta la más avanzada reproducida; pausar o retroceder no borra filas. Reiniciar restablece el progreso visible, no las predicciones guardadas. Se protege el cambio de fecha para no heredar el deslizador de otro día.

**Interfaz:** Título «Predicciones publicadas de este día». El bloque entero se oculta sin predicciones para la fecha. Retirar selector de ejecuciones/modelos y actualización de publicaciones externas; no consultar otro modelo ni reiniciar Spark en la reproducción. El mapa y las otras vistas se mantienen. No se eliminan scripts, modelos, checkpoints ni datos originales.

**Verificación:** 31 pruebas acotadas aprobadas: dos distritos a la misma hora sin colisiones, cardinalidad, selección vacía, fusión idempotente, conservación al retroceder y aislamiento de fecha. No se ejecutó otra inferencia Spark real ni una revisión visual. El almacenamiento es de sesión, no un registro permanente en disco.


### DEC-056 — Comprobación única del dashboard y CI preparada

**Fecha:** 4 de diciembre de 2026.

**Continuación:** Avanzar desde las funcionalidades A–F a calidad e integración del roadmap, sin nuevos controles, pestañas ni cambios del dashboard.

**Implementación:** Ejecutor único `tests/run_dashboard_checks.py` con ocho módulos y regresión JavaScript. Nueva prueba HTTP que recorre predicción diaria de dos distritos, histórico, enlace, reproducción y conservación al retroceder; usa predictor y agregados sintéticos. Añadir workflow de GitHub Actions para push/PR/manual con Python 3.10, Node 24, dependencias existentes y el mismo ejecutor. No añadir librerías de pruebas ni ejecutar Spark.

**Reproducibilidad:** Las pruebas usan únicamente entradas sintéticas y los dos archivos públicos necesarios de catálogo/cartografía. Comprobar el comando en una copia temporal de código/configuración/pruebas que excluye todos los datos procesados, modelos, métricas y ejecuciones. No mover ni eliminar originales.

**Resultado comprobado:** 55 pruebas Python y regresión JavaScript aprobadas en workspace y copia aislada, en menos de cuatro segundos para cada conjunto Python. Esto no sustituye una inspección visual ni una inferencia real del modelo multidistrito.

**Estado remoto:** CI configurada localmente, no ejecutada en GitHub. Ningún commit ni push. La primera ejecución remota depende de versionar y subir el conjunto de cambios del dashboard y la reorganización de src preexistente. Se mantiene esa casilla pendiente en el roadmap.


### DEC-057 — Limpieza aprobada del monitor retirado y ejecuciones duplicadas

**Fecha:** 4 de diciembre de 2026.

**Autorización:** El usuario aprobó con «Hagamoslo» el inventario presentado en reports/limpieza/inventario_limpieza.json. La propuesta se había validado en una copia temporal antes de solicitar autorización.

**Eliminaciones:** Módulo backend/dashboard_streaming.py del antiguo monitor y seis pruebas específicas de sus controles/lecturas retirados. Copia presentacion_poisson_nueva y dos ejecuciones de streaming/dashboard, contrastadas con la principal por SHA-256 de manifiesto, estado, predicciones, cierres e historial. Retirar caches de src/tests, log LaTeX, context.py sin referencias, src/.gitkeep y templates vacío.

**Código activo:** Renombrar dashboard_streaming_views.py a dashboard_history_views.py y test_dashboard_streaming.py a test_dashboard_history.py, conservando el histórico real y su prueba vigente. Actualizar imports, ejecutor de pruebas y referencias actuales. No modificar la interfaz, cálculos, modelos ni datos originales.

**Preservación:** Mantener presentacion_poisson con su evaluación y checkpoints, todos los paneles/modelos/comparaciones, productor 05 y pruebas de Spark ML y Structured Streaming. Mantener informes, presentación, memoria y cambios locales preexistentes fuera de la lista aprobada. No realizar commits, resets ni pushes.

**Validación:** 49 pruebas Python y comprobación JavaScript aprobadas en el workspace limpio. Sin referencias a los módulos retirados en código, tests, CI o guías actuales. Aproximadamente 14 MiB en disco identificados en el inventario de eliminación. Inventario marcado como aplicado y validado.

### DEC-058 — Contrato de salida y corrección única de Text-to-SQL

**Fecha.** 11 de diciembre de 2026.

**Contrato.** Identificar los seis indicadores por el alcance de la pregunta y las expresiones de salida verificadas. Aceptar alias equivalentes cuando el cálculo identifica el campo y rechazar un alias conocido que declare otro indicador. Los periodos de las referencias se usan solo para evaluar. Los contratos de producción describen tabla y campos sin fijar años ni resultados.

**Corrección.** Una propuesta admite un segundo intento por columna inexistente, error de enlace de DuckDB o contrato incompleto. El segundo prompt incluye el SQL inicial y su diagnóstico. Las prohibiciones estructurales prevalecen aunque el SQL también contenga una columna inexistente. Ambos intentos pasan por el mismo validador y proceso aislado. La salida conserva el diagnóstico del primer intento.

**Verificación.** La evaluación pasó de 23/27 a 25/27, con los seis casos principales correctos, tres rechazos fuera de alcance y ninguna regresión sobre los casos previamente correctos. Hubo tres reintentos y se recuperó uno. El otro caso recuperado era un alias semánticamente equivalente. Las tres preguntas de otros periodos coincidieron con DuckDB. Pasaron 14 pruebas locales. Las huellas de DuckDB y de los artefactos de FAISS se conservaron. Los resultados detallados quedaron en `data/processed/rag/text_to_sql_evaluacion_4c.jsonl`.

### Fuente común DuckDB para Dash y el asistente

**Decisión.** Las vistas de Dash consultan `madrid.duckdb` en solo lectura. El panel distrito-hora alimenta el resumen, los mapas, la lluvia y el contraste de predicción. Se conserva la distinción entre accidentes del panel y el total municipal de la tabla `accidentes`.

**Calidad.** La tabla `calidad_estaciones` contiene el agregado de publicaciones por fecha, estación y variable. Se actualiza por separado y permanece fuera del SQL generado por el asistente. Los modelos Spark y la cartografía siguen siendo artefactos independientes.

**Comprobación.** Coincidieron por clave y valor los agregados históricos de resumen, precipitación y calidad. Validamos reproducción y observaciones de días con 23, 24 y 25 horas, y una prueba sintética confirmó que las consultas nuevas observan cambios publicados sin reiniciar el proceso.
