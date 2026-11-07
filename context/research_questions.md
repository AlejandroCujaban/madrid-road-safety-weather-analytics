# Preguntas e hipótesis iniciales

Las hipótesis son propuestas, no resultados. Primero hay que construir una tabla de accidentes únicos y comprobar su calidad.

| ID | Pregunta | Hipótesis provisional | Contraste y límites |
|---|---|---|---|
| RQ-01 | ¿Cómo se distribuyen los accidentes por distrito, mes y hora? | La distribución varía por zona y franja. | Recuentos de expedientes únicos y cobertura; no son tasas. |
| RQ-02 | Entre los accidentes registrados, ¿varía el tipo según el clima? | La proporción de algunos tipos cambia con el clima. | Proporciones por categoría, distrito y hora; no mide riesgo ni causalidad. |
| RQ-03 | ¿Se relaciona el clima con el número de accidentes por distrito y periodo? | Algunos periodos lluviosos presentan más accidentes que periodos comparables. | Requiere clima externo para todos los periodos, incluidos ceros; tráfico o exposición para tasas. |
| RQ-04 | ¿Mejora el clima la predicción del número de accidentes de una franja futura? | Un modelo con clima mejora una referencia histórica sin clima. | Spark ML; separación cronológica y error absoluto medio frente a la referencia. Solo usar información disponible antes de la predicción. |

El análisis de gravedad queda para más adelante: requiere definir la agregación de lesiones de los originales por expediente; el archivo procesado no contiene lesiones.

