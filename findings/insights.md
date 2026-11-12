# Registro de hallazgos
Usar `templates/insight_template.md` para cada nuevo hallazgo. No borrar ni reemplazar registros previos sin anotación.

**No hay hallazgos validados inicialmente.**

### INS-001 — Perfil inicial del archivo integrado (2026-11-05)
- Evidencia: `reports/eda/perfil_inicial.json` y `reports/eda/ausentes.svg`, generados con `src/initial_profile.py` sobre `data/processed/accidentes_meteorologia_ordenado.csv`.
- 151.716 filas entre 2019-01-01 y 2026-08-31; 17.734 (11,69 %) sin estado meteorológico. Las variables meteorológicas externas presentan entre 32,01 % y 76,50 % de valores vacíos.
- Se observan valores numéricos que requieren revisión, como humedad relativa de -25 a 408,67 y temperatura mínima de -55. Hay 760 filas idénticas adicionales en las columnas disponibles.
- Limitaciones: el archivo carece de identificador de expediente; filas idénticas no demuestran accidentes duplicados. Los extremos IQR no son necesariamente errores; las unidades y la procedencia de extremos deben contrastarse. Perfil descriptivo, no validación de origen ni cobertura completa.

### INS-002 — Distribuciones de variables meteorológicas (2026-11-05)
- **Pregunta:** descripción inicial de las variables numéricas, sin contraste de hipótesis.
- **Datos y método:** `data/processed/accidentes_meteorologia_ordenado.csv`, SHA-256 `711ed9d9c845a056561dff678794a7b99a3f69fedb7f604714a44dcecb53548a`; unidad: fila. Se excluyen valores vacíos o no finitos por variable; histogramas de rango completo y detalle P1–P99, salvo precipitación positiva. No se eliminan extremos del conjunto completo.
- **Evidencia:** 42.585 de 45.743 valores disponibles de precipitación son cero; temperatura mediana 15,7 (Q1 10,2; Q3 23,65); humedad mediana 51 (Q1 33,5; Q3 72) y 11 valores fuera de 0–100. Velocidad del viento: mediana 1,1, P99 4,45 y máximo 227,83.
- **Artefactos:** `reports/eda/distribuciones_numericas.html`, `reports/eda/distribuciones_numericas.json` y `src/numeric_distributions.py`.
- **Limitaciones:** unidades y extremos pendientes de contraste con las fuentes; ausencias abundantes y cobertura desigual; los resultados describen filas con accidentes, no la meteorología general. El identificador del accidente no está en este archivo. Dirección del viento es circular.
- **Estado:** Ejecutado; revisión del estudiante pendiente.

### INS-003 — Relaciones meteorológicas descriptivas (2026-11-05)
- **Datos:** archivo integrado, SHA-256 `711ed9d9c845a056561dff678794a7b99a3f69fedb7f604714a44dcecb53548a`; unidad: fila. Pares completos, valores finitos; sin inferencia causal.
- **Evidencia:** temperatura y humedad: Pearson −0,748 (n=99.803; P1–P99 en ambas variables: −0,747, n=96.264). Temperatura y radiación: 0,544 (n=35.527). Viento y presión: −0,794 (n=40.546), pero −0,262 al restringir ambas variables a P1–P99 (n=39.469), lo que muestra sensibilidad a extremos.
- **Estado registrado y precipitación:** entre pares completos, precipitación positiva en 349/33.575 filas de despejado y 1.602/3.005 de lluvia débil; no son proporciones de riesgo.
- **Artefactos:** `reports/eda/relaciones_iniciales.html`, `reports/eda/relaciones_iniciales.json`, `src/initial_relationships.py`.
- **Limitaciones:** mediciones repetidas por distrito y hora, faltantes numerosos, diferencias de muestras, extremos y cobertura de estaciones; sin ajuste por periodo o distrito. El archivo solo contiene accidentes y no permite estimar riesgo.
- **Estado:** Ejecutado; revisión del estudiante pendiente.

### INS-004 — Perfil de calidad de los accidentes originales (2026-11-11)
- **Datos y método:** los 8 archivos `data/accidentes/accidentes-2019.csv` a `accidentes-2026.csv`, leídos con pandas como texto (sep `;`, UTF-8 con BOM) y con espacios recortados; unidad: fila (implicado). Solo perfil, sin transformar los originales.
- **Evidencia:** 355.639 filas y 151.716 expedientes (2,34 implicados de media, máximo 44); ningún expediente aparece en dos archivos ni tiene conflictos en fecha, hora, distrito, tipo, estado meteorológico, coordenadas o localización. Todas las fechas son válidas (2019-01-01 a 2026-08-31) y coinciden con el año del archivo.
- **Incidencias:** los nulos se codifican como `NULL` hasta 2023 y como cadena vacía desde 2024. Hay además valores «Se desconoce» y «Desconocido» (`rango_edad` 38.928 y `sexo` 37.950 filas). `lesividad` falta en el 44,9 % de las filas (48,6 % de conductores, 7,4 % de peatones); el 58,4 % de los accidentes tiene al menos un valor conocido. `positiva_droga` solo contiene «1» (1.154) o nulo. En 2026 las coordenadas usan coma decimal (33.314 filas); hay 5 coordenadas 0 y 75 filas vacías o fuera del rango aproximado de Madrid. Variantes de categoría: «LLuvia intensa», «Autobus EMT» frente a «Autobús», «Peatón (atropello sc)». El 85,7 % de las horas tiene minutos múltiplos de 5. Hay 14.828 filas idénticas, que pueden ser implicados distintos con los mismos atributos.
- **Limitaciones:** la semántica de los nulos de `lesividad` y `positiva_droga` y el sistema de referencia de las coordenadas no se han contrastado con la documentación de origen.
- **Estado:** Ejecutado; revisión del estudiante pendiente.

### INS-005 — Preprocesado de accidentes (2026-11-11)
- **Datos y método:** `data/accidentes/accidentes-*.csv` con `src/accident_preprocessing.py` (PySpark 4.2.0). Detalle en `docs/accident_preprocessing.md`; resumen en `reports/preprocesado/resumen_accidentes.json`.
- **Evidencia:** 355.639 implicados conservados y 151.716 accidentes, uno por expediente, sin conflictos en los campos del accidente. 6 filas con `#¡VALOR!` en ambas coordenadas (2020) pasan a nulo. Peor gravedad conocida por accidente: ileso 20.272, leve 64.366, grave 3.695, fallecido 214, desconocida 63.169. `grave_o_fallecido` es verdadero en 3.909 de 88.547 accidentes con gravedad conocida (4,4 %).
- **Pruebas:** 11 pruebas unitarias con datos sintéticos (`tests/test_accident_cleaning.py`), superadas.
- **Limitaciones:** significado de los vacíos de `lesividad` sin contrastar; «fallecido» solo cuenta muertes en 24 h; los vehículos se cuentan por conductores; sin festivos. No probado con PySpark 3.5.7, la versión de `requirements.txt`.
- **Estado:** Ejecutado; revisión del estudiante pendiente.

### INS-006 — Modelos de recuento diario por distrito (2026-11-11)
- **Datos y método:** rejilla distrito × día desde `data/processed/accidentes.parquet`; variables de calendario y de días anteriores; Spark ML (PySpark 4.2.0). Entrenamiento hasta 2025-08 sin COVID, validación 2025-09 a 2026-02, flujo 2026-03 a 2026-08. Detalle en `docs/count_models.md`; métricas en `reports/modelos/conteos/metricas.json`.
- **Evidencia:** en el periodo de flujo, MAE distrito-día de 1,35 (GLM Poisson, el mejor en validación) a 1,40 (árbol), frente a 1,43–1,86 de las referencias. MAE ciudad-día de 7,3 frente a 9,6–11,4. El límite por azar de Poisson es ~1,30 por distrito-día y ~6 en la ciudad.
- **Pruebas:** 14 pruebas unitarias superadas, incluida una que comprueba que las variables del día t no usan su propio recuento.
- **Limitaciones:** sin exposición al tráfico; festivos aproximados; la Semana Santa de 2026 se sobreestima; diferencias entre modelos pequeñas.
- **Estado:** Ejecutado; revisión del estudiante pendiente.
