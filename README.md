# Proyecto de análisis exploratorio visual con copiloto IA

El trabajo requiere Spark ML y Spark Structured Streaming; las ampliaciones para una alta calificación se eligen por el equipo. Los requisitos y su estado se describen en [requisitos académicos](context/academic_requirements.md) y la [guía de desarrollo Python](protocols/python_development.md), que incluye pruebas y CI. Estar documentado no implica que el modelo, el streaming, las pruebas o CI estén implementados.

El equipo y los asistentes pueden consultar la [hoja de ruta](docs/roadmap.md) para conocer las etapas propuestas, dependencias y estimaciones orientativas.

## Pipeline de accidentes y meteorología

El punto de entrada es `src/accident_weather_pipeline.py`. Requiere Python 3.10 o superior, PySpark 3.5.7 y Java compatible. Desde esta carpeta, con el entorno Python activado:

```bash
python src/accident_weather_pipeline.py --output data/processed/accidentes_meteorologia_nuevo.csv
python src/validate_weather_pipeline.py data/processed/accidentes_meteorologia_nuevo.csv
```

La salida debe ser nueva. Si `SPARK_HOME` apunta a otra versión de Spark, en Linux ejecuta el primer comando con `env -u SPARK_HOME` delante. El programa muestra el progreso y genera un único CSV final, sin guardar tablas intermedias.

| Archivo | Responsabilidad |
|---|---|
| `src/accidents.py` | Consolida registros por expediente y marca conflictos. |
| `src/stations.py` | Relaciona estaciones con distritos usando la configuración. |
| `src/weather.py` | Pasa las mediciones a horas, filtra valores válidos y agrega por distrito. |
| `src/dataset.py` | Une accidentes y meteorología manteniendo accidentes sin mediciones. |
| `src/reading.py` | Lee los CSV originales. |
| `src/validate_weather_pipeline.py` | Comprueba unicidad y cobertura del resultado. |
| `config/districts.json` | Nombres y códigos de distrito y asignación de cada estación. |

Entradas: `data/accidentes/accidentes-*.csv`, `data/meteorologia/*.csv` y `data/estaciones/estaciones-metereologicas.csv`. Las fuentes originales se comparten en el repositorio; `data/processed/` se excluye y se genera localmente. Antes de redistribuir o reutilizar los originales, verificar sus condiciones de licencia y privacidad. La asignación de estaciones proviene de sus coordenadas y los límites municipales; al incorporar una nueva estación hay que revisarla y actualizar el JSON. Hay cuatro meses meteorológicos ausentes y no todos los distritos tienen estaciones. Una medición de distrito es un promedio de estaciones disponibles, no necesariamente del lugar del accidente. Verificar el tratamiento de cambios de hora antes de usar el resultado para decisiones operativas. El dataset contiene solo accidentes, por lo que no basta para entrenar una predicción de ocurrencia sin añadir periodos sin accidentes.

Los scripts anteriores se conservan en `src/legacy/` como referencia: su gráfico cuenta filas replicadas como accidentes y no debe usarse para sacar conclusiones.

## Preprocesado de accidentes y modelos de recuento (Spark ML)

Este trabajo usa **solo los datos de accidentes**; la meteorología y el pipeline anterior quedan fuera. Se hace en tres pasos, con documentación detallada en `docs/` y registro en `findings/` (INS-004 a INS-006, DEC-013 y DEC-014).

### 1. Perfil de calidad
Los 8 archivos de accidentes (2019 – agosto 2026) tienen 355.639 filas, una por **implicado**, y 151.716 accidentes (`num_expediente`). Los campos del accidente nunca se contradicen dentro de un expediente. Problemas encontrados:
- Los ausentes se escriben `NULL` hasta 2023 y como cadena vacía desde 2024.
- En 2026 las coordenadas usan coma decimal; 6 filas tienen `#¡VALOR!` (error de Excel).
- La gravedad (`lesividad`) falta en el 45 % de los implicados y en todos los implicados del 42 % de los accidentes. El vacío no equivale a «Sin asistencia sanitaria» (código 14); su significado está pendiente de contrastar con la fuente.
- `positiva_droga` solo registra positivos: un nulo no es un negativo.

### 2. Preprocesado (`src/accident_preprocessing.py`)
Genera dos tablas Parquet en `data/processed/` (no se suben a Git; se regeneran):
- **`accidentes_implicados.parquet`** (una fila por implicado): ausentes unificados, fecha y hora tipadas (hora local sin zona, para que los cambios de hora no la desplacen), coordenadas corregidas o anuladas si no son válidas, y grupos de meteorología (5), vehículo (42 tipos → 8), persona (conductor, pasajero, peatón) y edad (9). La gravedad se pasa a la escala de la DGT: ileso, leve, grave (ingreso > 24 h) y fallecido; los vacíos quedan como desconocidos. Se eliminan la dirección y el número (texto libre sensible).
- **`accidentes.parquet`** (una fila por accidente): campos del accidente, variables de calendario, número de implicados por tipo, vehículos por grupo (contados por conductores, uno por vehículo), indicadores de peatón, moto, bici/VMP y vehículo pesado, alcohol y drogas, y la peor gravedad conocida.

El programa no sobrescribe salidas y se detiene si se pierden filas o aparece un valor sin grupo. Detalle en [docs/accident_preprocessing.md](docs/accident_preprocessing.md).

### 3. Predicción de accidentes diarios por distrito (`src/count_models.py`)
Objetivo: predecir cuántos accidentes habrá en cada distrito al día siguiente, con información disponible al cierre del día anterior, para aplicarlo después en **Structured Streaming**.
- **Datos:** rejilla completa de 21 distritos × día, con 0 en los días sin accidentes.
- **Variables:** distrito, día de la semana, mes, festivos aproximados, tendencia y recuentos de días anteriores (ayer, hace 7 días, medias de 7 y 28 días).
- **Periodos:** entrenamiento hasta agosto de 2025 sin el periodo COVID (marzo 2020 – junio 2021); validación de septiembre de 2025 a febrero de 2026 para elegir hiperparámetros; **los últimos 6 meses (marzo – agosto 2026) se reservan para el flujo** y la evaluación final.
- **Modelos:** tres referencias simples y cinco regresores de Spark ML.

| Modelo | MAE distrito-día | MAE ciudad-día |
|---|---|---|
| Referencia: media de los 4 mismos días de la semana | 1,53 | 9,6 |
| **GLM Poisson** (mejor en validación) | **1,35** | **7,3** |
| Gradient boosted trees | 1,37 | 7,4 |
| Regresión lineal | 1,36 | 7,6 |
| Random forest | 1,39 | 7,8 |
| Árbol de decisión | 1,40 | 8,0 |

Resultados en el periodo de flujo. Todos los modelos mejoran las referencias, pero se parecen entre sí: con ~2,8 accidentes por distrito y día, el azar ya produce un error de ~1,30 aunque se conociera la tasa exacta. El mejor modelo se guarda en `models/conteos/` (no se sube a Git). Detalle y gráfico en [docs/count_models.md](docs/count_models.md).

### Cómo reproducirlo
```bash
python3 -m venv .venv
.venv/bin/pip install pyspark==4.2.0 numpy pandas pyarrow matplotlib pytest
.venv/bin/python src/accident_preprocessing.py   # data/processed/*.parquet
.venv/bin/python src/count_models.py             # reports/modelos/conteos/ y models/conteos/
.venv/bin/python src/plot_count_models.py
.venv/bin/python -m pytest tests                 # 14 pruebas unitarias
```
Probado con PySpark 4.2.0, Python 3.14 y Java 21. `requirements.txt` fija PySpark 3.5.7, que no se instala en Python 3.14: el equipo debe decidir la versión.

### Pendiente
- Contrastar el significado de los vacíos de gravedad con la documentación de origen.
- Añadir periodos vacacionales (la Semana Santa de 2026 se sobreestimó) y revisar los festivos.
- Demostración de Structured Streaming sobre marzo – agosto 2026 con el modelo guardado.
- CI con GitHub Actions.

Kit docente reutilizable para un máster de Ciencia de Datos. El alumno introduce su CSV en `data/` (o lo adjunta al chat), rellena archivos de `context/` y conversa con una IA que consulta `AGENTS.md`.

## Inicio rápido
1. Completar los campos `[PENDIENTE]` de `context/` con información **real** del trabajo.
2. Colocar CSV en `data/` (no publicar datos sensibles) o adjuntarlo directamente en el chat.
3. Pedir: «Lee `AGENTS.md` y los archivos de contexto. Resume objetivo, estructura de datos y riesgos antes de explorar».
4. Pedir un perfilado inicial, validar las cifras y realizar un primer gráfico con Plotly.
5. Tras cada análisis, el copiloto sugerirá hasta tres exploraciones, **sin ejecutarlas**; el alumno elige.
6. Guardar notebooks, gráficos y hallazgos verificables; entregar resultados y registro de interacción si la asignatura lo solicita.

## Compatibilidad
- **Codex / otros agentes compatibles con `AGENTS.md`:** iniciar desde la raíz del repositorio.
- **Claude Code:** utilizar `CLAUDE.md` como punto de entrada.
- **GitHub Copilot:** usar `.github/copilot-instructions.md`.
- **Chat convencional con CSV:** adjuntar el dataset y pegar `AGENTS.md` más el contenido relevante de `context/`/`protocols/`. Subir un ZIP no garantiza que la IA lea automáticamente todos los archivos.

## Estructura
- `context/`: negocio/dominio, objetivos, fuentes y diccionario.
- `protocols/`: calidad, EDA, diseño visual, validación y modos IA.
- `findings/`: registro acumulativo de hipótesis, hallazgos y decisiones.
- `templates/`: plantillas de ficha y de informe final.
- `data/`, `notebooks/`, `src/`, `reports/`: artefactos del estudiante.

## Importante
Las plantillas `[PENDIENTE]` **no son evidencia**. Revisar privacidad, licencias y condiciones de la herramienta elegida antes de compartir o reutilizar datasets.
