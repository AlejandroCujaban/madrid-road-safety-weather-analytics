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
