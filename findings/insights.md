# Registro de hallazgos
Usar `templates/insight_template.md` para cada nuevo hallazgo. No borrar ni reemplazar registros previos sin anotación.

**No hay hallazgos validados inicialmente.**

### INS-001 — Perfil inicial del archivo integrado (2026-11-05)
- Evidencia: `reports/eda/perfil_inicial.json` y `reports/eda/ausentes.svg`, generados con `src/perfilado_inicial.py` sobre `data/processed/accidentes_meteorologia_ordenado.csv`.
- 151.716 filas entre 2019-01-01 y 2026-08-31; 17.734 (11,69 %) sin estado meteorológico. Las variables meteorológicas externas presentan entre 32,01 % y 76,50 % de valores vacíos.
- Se observan valores numéricos que requieren revisión, como humedad relativa de -25 a 408,67 y temperatura mínima de -55. Hay 760 filas idénticas adicionales en las columnas disponibles.
- Limitaciones: el archivo carece de identificador de expediente; filas idénticas no demuestran accidentes duplicados. Los extremos IQR no son necesariamente errores; las unidades y la procedencia de extremos deben contrastarse. Perfil descriptivo, no validación de origen ni cobertura completa.

### INS-002 — Distribuciones de variables meteorológicas (2026-11-05)
- **Pregunta:** descripción inicial de las variables numéricas, sin contraste de hipótesis.
- **Datos y método:** `data/processed/accidentes_meteorologia_ordenado.csv`, SHA-256 `711ed9d9c845a056561dff678794a7b99a3f69fedb7f604714a44dcecb53548a`; unidad: fila. Se excluyen valores vacíos o no finitos por variable; histogramas de rango completo y detalle P1–P99, salvo precipitación positiva. No se eliminan extremos del conjunto completo.
- **Evidencia:** 42.585 de 45.743 valores disponibles de precipitación son cero; temperatura mediana 15,7 (Q1 10,2; Q3 23,65); humedad mediana 51 (Q1 33,5; Q3 72) y 11 valores fuera de 0–100. Velocidad del viento: mediana 1,1, P99 4,45 y máximo 227,83.
- **Artefactos:** `reports/eda/distribuciones_numericas.html`, `reports/eda/distribuciones_numericas.json` y `src/distribuciones_numericas.py`.
- **Limitaciones:** unidades y extremos pendientes de contraste con las fuentes; ausencias abundantes y cobertura desigual; los resultados describen filas con accidentes, no la meteorología general. El identificador del accidente no está en este archivo. Dirección del viento es circular.
- **Estado:** Ejecutado; revisión del estudiante pendiente.

### INS-003 — Relaciones meteorológicas descriptivas (2026-11-05)
- **Datos:** archivo integrado, SHA-256 `711ed9d9c845a056561dff678794a7b99a3f69fedb7f604714a44dcecb53548a`; unidad: fila. Pares completos, valores finitos; sin inferencia causal.
- **Evidencia:** temperatura y humedad: Pearson −0,748 (n=99.803; P1–P99 en ambas variables: −0,747, n=96.264). Temperatura y radiación: 0,544 (n=35.527). Viento y presión: −0,794 (n=40.546), pero −0,262 al restringir ambas variables a P1–P99 (n=39.469), lo que muestra sensibilidad a extremos.
- **Estado registrado y precipitación:** entre pares completos, precipitación positiva en 349/33.575 filas de despejado y 1.602/3.005 de lluvia débil; no son proporciones de riesgo.
- **Artefactos:** `reports/eda/relaciones_iniciales.html`, `reports/eda/relaciones_iniciales.json`, `src/relaciones_iniciales.py`.
- **Limitaciones:** mediciones repetidas por distrito y hora, faltantes numerosos, diferencias de muestras, extremos y cobertura de estaciones; sin ajuste por periodo o distrito. El archivo solo contiene accidentes y no permite estimar riesgo.
- **Estado:** Ejecutado; revisión del estudiante pendiente.
