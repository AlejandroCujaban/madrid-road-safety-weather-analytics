# Predicción de accidentes diarios por distrito (Spark ML)

**Objetivo:** predecir el número de accidentes de cada distrito para el día siguiente con información disponible al cierre del día anterior, para aplicarlo después en un flujo (Structured Streaming) sobre los últimos 6 meses.

## Datos y periodos
Fuente: `data/processed/accidentes.parquet` (ver `accident_preprocessing.md`). Rejilla completa de 21 distritos × día con 0 en los días sin accidentes; se excluyen 4 accidentes sin distrito.

| Periodo | Fechas | Uso | Filas distrito-día |
|---|---|---|---|
| Entrenamiento | 2019-01-29 a 2025-08-31, sin 2020-03-01 a 2021-06-30 (COVID) | ajustar modelos | 40.320 |
| Validación | 2025-09-01 a 2026-02-28 | elegir hiperparámetros y modelo | 3.801 |
| Flujo | 2026-03-01 a 2026-08-31 | reservado para streaming; evaluación final | 3.864 |

Tras elegir los parámetros en validación, cada modelo se reentrena con entrenamiento + validación antes del periodo de flujo.

## Variables (`src/count_features.py`)
- **Calendario:** distrito, día de la semana, mes, festivo, víspera de festivo, tendencia (años desde 2019). Festivos aproximados: nacionales fijos, Jueves y Viernes Santo, 2 de mayo, 15 de mayo y 9 de noviembre; no se modelan traslados a lunes ni cambios anuales del calendario autonómico.
- **Historia del distrito (solo días anteriores):** accidentes del día anterior y de hace 7 días, media de 7 y 28 días, media de los 4 mismos días de la semana anteriores; media diaria por distrito de toda la ciudad en los 7 días anteriores.

## Resultados (`src/count_models.py`)
MAE = error medio absoluto. «Ciudad» suma las predicciones de los 21 distritos por día.

| Modelo | Parámetros elegidos | MAE distrito-día (validación) | MAE distrito-día (flujo) | MAE ciudad-día (flujo) | Error % ciudad (flujo) |
|---|---|---|---|---|---|
| Referencia: mismo día semana anterior | – | 1,91 | 1,86 | 11,4 | 22,1 % |
| Referencia: media 4 mismos días de semana | – | 1,59 | 1,53 | 9,6 | 19,6 % |
| Referencia: media 28 días | – | 1,49 | 1,43 | 10,8 | 21,8 % |
| Regresión lineal | – | 1,42 | 1,36 | 7,6 | 14,3 % |
| **GLM Poisson** | regParam 0 | **1,41** | **1,35** | **7,3** | **13,6 %** |
| Árbol de decisión | maxDepth 6 | 1,44 | 1,40 | 8,0 | 15,4 % |
| Random forest | 100 árboles, maxDepth 12 | 1,43 | 1,39 | 7,8 | 15,5 % |
| Gradient boosted trees | 50 iteraciones, maxDepth 4 | 1,42 | 1,37 | 7,4 | 14,2 % |

![Modelos de conteo](../reports/modelos/conteos/modelos_conteo.png)

- Todos los modelos de Spark ML mejoran las referencias, sobre todo en la ciudad (7,3–8,0 frente a 9,6–11,4 accidentes/día).
- Las diferencias entre modelos son pequeñas. Con ~2,8 accidentes por distrito y día, el azar de un proceso de Poisson ya produce un MAE de ~1,30 aunque se conociera la tasa exacta (~6 en la ciudad), así que el margen de mejora por distrito es muy limitado.
- Las variables más importantes en los árboles son la media de 28 días, el distrito y el día de la semana.
- El modelo elegido por validación (GLM Poisson) se guarda en `models/conteos/mejor_modelo` (excluido de Git) para el flujo.
- La Semana Santa de 2026 (2–5 de abril) quedó por encima de lo observado en todos los modelos: los festivos están en las variables, pero el periodo vacacional completo no.

## Reproducir
```bash
python -m venv .venv && .venv/bin/pip install pyspark==4.2.0 numpy pandas pyarrow matplotlib pytest
.venv/bin/python src/count_models.py        # reports/modelos/conteos/ y models/conteos/
.venv/bin/python src/plot_count_models.py
.venv/bin/python -m pytest tests
```
Probado con PySpark 4.2.0, Python 3.14 y Java 21. `requirements.txt` fija PySpark 3.5.7, que no es compatible con Python 3.14; el equipo debe decidir la versión.

## Limitaciones
Sin datos de tráfico (exposición): se predicen recuentos, no riesgo. Festivos aproximados. Los días de COVID se excluyen del entrenamiento, pero las medias móviles posteriores a junio de 2021 pueden arrastrar algo de ese periodo durante 28 días.
