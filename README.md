# Predicción de accidentes y meteorología en Madrid

Proyecto académico para estimar la probabilidad de que se registre al menos un accidente de tráfico en un distrito de Madrid durante una hora. Usa los datos de accidentes de la Policía Municipal y las mediciones horarias y el catálogo de estaciones de la red meteorológica del Ayuntamiento de Madrid.

## Funcionamiento y estado

- **Implementado.** El pipeline batch de Python y PySpark consolida los accidentes y genera un CSV con meteorología por distrito y hora cuando hay mediciones. También existen un validador de cobertura del CSV y dos informes EDA independientes que se generan con `python src/backend/eda_ayuntamiento.py` y `python src/backend/eda_aemet.py`.
- **Implementado.** El panel distrito-hora incluye ceros cuando no haya accidentes registrados en el periodo analizado. El panel incorpora mediciones de la fuente meteorológica independiente incluso en horas sin accidentes.
- **Implementado.** Spark ML compara una regresión de distrito y calendario, su variante meteorológica y una referencia de frecuencia histórica. Las observaciones de la propia hora sirven para un análisis retrospectivo. La predicción anticipada requiere información disponible al emitirla. [Comparación de 2025](reports/comparacion_entrenamientos.csv)
- **Implementado y comprobado.** Structured Streaming reproduce datos históricos de 2026 con Poisson A, historial anterior a cada predicción, checkpoints y evaluación. La jornada del 15 de marzo de 2026 concilia sus 504 casillas con batch. GBT_A se conserva con `--modelo gbt`. Entrenamiento 2019–2024, validación 2025 y 2026 para demostración y evaluación final. [Comandos](docs/user_guide.md#paso-05--structured-streaming-con-históricos-de-2026).

- **Rama opcional implementada.** Los pasos 01.2, 01.3 y 02.2 preparan un dataset diario independiente de AEMET, limitado a estaciones dentro del municipio de Madrid. 02.3 prepara todas las horas de 2019–2026 para los cinco distritos cubiertos y reconstruye la lluvia durante tres franjas alrededor del pico UTC. Conserva los campos de fuente y documenta los supuestos en calidad.csv y calidad.json. 03.2 entrena la base por estación y 04.2, 04.4 y 04.6 entrenan con meteorología AEMET. [Guía de ejecución](docs/user_guide.md).

- **Implementado.** Modelos de recuento (pasos 03.5, 03.6 y 04.7–04.10) que predicen cuántos accidentes habrá por distrito y día o por distrito y hora, con y sin meteorología municipal o AEMET. Usan el mismo panel 02.1; los horarios se comparan con los clasificadores convirtiendo la tasa predicha en P(≥1 accidente). [Guía](docs/user_guide.md#modelos-de-recuento-de-las-fases-03-y-04)

Cada entrenamiento de las fases 03 y 04 actualiza la tabla con su dataset, muestra y métricas de validación. [Comparación de entrenamientos](reports/comparacion_entrenamientos.csv)

## Estructura

| Ruta | Contenido |
|---|---|
| `data/` | CSV originales y salida procesada local |
| `src/backend/` | Preparación de datos, análisis exploratorio, Spark ML, streaming y consultas del dashboard |
| `src/frontend/` | Aplicación Dash, figuras, mapas y estilos en `assets/` |
| `config/` | Catálogo de distritos y asignación de estaciones |
| `reports/` | Resultados del análisis exploratorio y comprobaciones de datos |
| `docs/` y `findings/` | Documentación de trabajo y bitácora |

## Dashboard local

Filtros de fechas y distritos, indicadores y evolución temporal con Plotly Dash. El dashboard y el asistente consultan `data/processed/madrid.duckdb`:

```bash
.venv/bin/python src/frontend/dashboard.py
```

Incluye mapas por distrito y reproducción histórica de acumulación diaria (etapa 2).
La etapa 3 añade calidad de estaciones y comparación descriptiva de accidentes y precipitación.
Con las dependencias de `requirements.txt` instaladas, abre `http://127.0.0.1:8050`. La guía explica cómo construir DuckDB y actualizar la tabla de calidad de estaciones.
Consulta los detalles y las validaciones en la [guía local](docs/user_guide.md#dashboard-local--etapa-1).

## Documentación del proyecto

- [Guía de ejecución local](docs/user_guide.md)
- [Catálogo de datos](docs/dataset.md)
- [Hoja de ruta](docs/roadmap.md)
- [Guía de desarrollo](AGENTS.md)
- [Bitácora de decisiones](findings/decisions.md)

Los informes están en [EDA Ayuntamiento](reports/eda/ayuntamiento/eda.html) y [EDA AEMET](reports/eda/aemet/eda.html). Cada carpeta incluye los resúmenes CSV y JSON de su fuente.


## Comprobaciones rápidas del dashboard

Desde la raíz, con las dependencias de `requirements.txt` y Node.js disponibles:

```bash
.venv/bin/python tests/run_dashboard_checks.py
```

Ejecuta 49 pruebas sintéticas y la regresión JavaScript de tamaño/encuadre, sin iniciar Spark ni usar modelos o paneles locales. Usa los catálogos públicos y la cartografía ya incluidos. El workflow `.github/workflows/dashboard_checks.yml` prepara el mismo comando para pushes, pull requests y ejecución manual. Comprobado localmente y en una copia aislada; la primera ejecución remota de GitHub Actions sigue pendiente.
