# Hoja de ruta del proyecto

Revisión inicial: 7 de noviembre de 2026. Esta es una planificación orientativa, no una relación de funcionalidades verificadas. Antes de iniciar una tarea, revisar el código, los registros de `findings/` y los requisitos actuales; actualizar el estado y enlazar evidencias al completar avances relevantes. La selección y prioridad de tareas corresponden al equipo.

## Estado de partida

- **Documentado:** objetivo, preguntas, requisitos académicos, guía Python y bitácora.
- **Disponible:** fuentes locales compartidas, código de integración PySpark y EDA inicial con informe y visualizaciones. La calidad, cobertura y procedencia de los datos requieren más revisión.
- **Pendiente:** contrastar las hipótesis principales sobre accidentes; implementar y evaluar Spark ML y Structured Streaming; completar pruebas, CI y tablero. Ambos componentes Spark son requisitos obligatorios, aunque puedan tener distinto peso.

## Etapas propuestas

| Etapa | Trabajo y criterio orientativo de finalización | Estado inicial | Esfuerzo estimado |
|---|---|---|---|
| 1. Validar datos y pipeline | Verificar origen, licencia, cobertura, identificador de expediente, conflictos, estaciones, horas y uniones; documentar incidencias y conservar un identificador para comprobar accidentes únicos. | Pendiente de validación adicional | 10–20 h |
| 2. Completar EDA de accidentes | Analizar accidentes únicos por distrito y periodo, y tipos según clima registrado; documentar denominadores, gráficos y límites. | Pendiente | 8–15 h |
| 3. Preparar datos para predicción | Construir registros por distrito y franja, incluidos periodos con cero accidentes; incorporar meteorología disponible antes de predecir y evaluar su cobertura. | Pendiente | 8–15 h |
| 4. Implementar Spark ML | Comparar al menos un modelo candidato con una referencia histórica usando separación cronológica y métricas documentadas. | Pendiente | 10–20 h |
| 5. Implementar Structured Streaming | Procesar eventos por ventanas y demostrar resultados con reproducción histórica, simulación o una fuente real; indicar claramente cuál se utiliza. | Pendiente | 8–15 h |
| 6. Pruebas y CI | Añadir pruebas unitarias y de integración con datos pequeños, documentación y GitHub Actions; verificar su ejecución. | Guía disponible; implementación pendiente | 8–15 h |
| 7. Tablero y entrega | Preparar una visualización proporcionada al tiempo disponible, reunir resultados, actualizar el informe y ensayar la demostración. | Pendiente | 8–15 h |

Las cifras son estimaciones iniciales del esfuerzo conjunto, no plazos comprometidos. Se estimó un total aproximado de 60–110 horas con posibles solapamientos; depende del tamaño del equipo, la experiencia, la rúbrica y, especialmente, la calidad de los datos. Revisar estas cifras cuando se conozcan esos factores.

## Dependencias y prioridades

Empezar por la calidad de los accidentes y la cobertura meteorológica. Después, la preparación de datos y Spark ML pueden avanzar en paralelo con la demostración de streaming. Para comparar tasas de riesgo se necesitan datos de exposición, que están pendientes; los recuentos de accidentes no son tasas.

Para aspirar a una alta calificación, el equipo debe seleccionar ampliaciones según el enunciado y la rúbrica. La integración de fuentes y el desarrollo asistido por IA con pruebas y CI son candidatos alineados con el proyecto; no se garantiza que basten por sí solos. Kafka, Flink, Dask y Ray son opciones adicionales, no requisitos individuales obligatorios.

Consultar [requisitos académicos](../context/academic_requirements.md), [preguntas e hipótesis](../context/research_questions.md), [hipótesis registradas](../findings/hypotheses.md), [hallazgos](../findings/insights.md) y [decisiones](../findings/decisions.md). Ninguna estimación o propuesta autoriza a presentar trabajo pendiente como realizado.
