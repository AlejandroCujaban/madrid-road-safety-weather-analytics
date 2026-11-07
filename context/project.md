# Proyecto: accidentes y meteorología en Madrid

**Asignatura:** Análisis Visual de Datos y Big Data.

**Objetivo:** crear un prototipo académico de apoyo a la planificación de seguridad vial que explore la relación entre meteorología y accidentes registrados en Madrid y evalúe predicciones por zona y franja horaria.

**Usuario principal propuesto:** equipo municipal de planificación de seguridad vial y movilidad. La Policía Municipal sería usuaria secundaria para estudiar medidas preventivas. Las decisiones corresponden a profesionales.

**Alcance:** archivos históricos locales de 2019 a 2026; comprobar cobertura efectiva, especialmente del último año. Trabajar inicialmente por accidente, distrito y periodo.

**Entregables previstos:** controles de calidad, tablero interactivo, modelo Spark ML y demostración de Spark Structured Streaming mediante reproducción histórica o eventos simulados. Son objetivos, no funcionalidades ya implementadas.

**Requisitos académicos:** Spark ML y Structured Streaming son obligatorios, aunque puedan tener distinto peso. Para aspirar a una alta calificación se requieren ampliaciones elegidas por el equipo. El desarrollo asistido por IA contempla descripción del proyecto, guías Python con pruebas unitarias y de integración, documentación y GitHub Actions. Detalle y estado en `context/academic_requirements.md` y `protocols/python_development.md`.

**Modelo candidato:** predecir el número de accidentes por distrito y franja futura usando variables temporales y meteorología disponible antes de la predicción. Comparar con una referencia histórica sencilla. Para ello se necesita una fuente meteorológica independiente que incluya periodos sin accidentes.

