# Requisitos académicos del trabajo

Estos requisitos fueron facilitados por el estudiante. Se aplican al proyecto de accidentes y meteorología descrito en `project.md`; los ejemplos de tráfico no sustituyen su objetivo ni constituyen fuentes seleccionadas.

## Obligatorios

El trabajo debe utilizar una o varias fuentes seleccionadas por el equipo e incluir **Spark ML** y **Spark Structured Streaming**. Ambas partes pueden tener distinto peso. Su presencia en el plan no demuestra que estén implementadas o evaluadas: documentar código, datos, ejecución y resultados verificables antes de afirmarlo.

En este proyecto se plantea evaluar predicciones de recuentos por distrito y franja con Spark ML frente a una referencia histórica, y demostrar Structured Streaming mediante reproducción histórica o eventos simulados. Son propuestas por desarrollar, sujetas a disponibilidad y calidad de datos. Distinguir claramente simulación, reproducción y tiempo real; no presentar una reproducción histórica como flujo en directo.

El enunciado ofrece como ejemplo alternativo datos municipales de [tráfico en tiempo real](https://datos.madrid.es/dataset/202087-0-trafico-intensidad) y su [histórico](https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico), con análisis temporal y detección de congestión. Este ejemplo ilustra los requisitos: no se han seleccionado ni validado esas fuentes para el proyecto actual.

## Ampliaciones adicionales

Para aspirar a una alta calificación, el enunciado pide extender los requisitos obligatorios con apartados adicionales elegidos por el equipo. Ejemplos: integrar fuentes diversas (como meteorología de AEMET en el ejemplo de tráfico), comparar Spark ML con Dask o Ray, comparar Structured Streaming con Flink o emplear Kafka para ingesta. Son opciones, no tareas obligatorias individuales ni decisiones ya tomadas. La integración de accidentes y meteorología del proyecto puede ser una candidata, pero su suficiencia como ampliación depende de la ejecución, evidencia y criterios de evaluación.

Si se utiliza desarrollo asistido por IA, el enunciado incluye entre los apartados adicionales describir el proyecto en `AGENTS.md`, incorporar guías de codificación en Python con apartados de pruebas unitarias y de integración, documentación y scripts de integración continua con GitHub Actions. Este proyecto usa asistencia de IA; las guías están en `protocols/python_development.md`. Las pruebas y el flujo de CI deben implementarse y verificarse en el trabajo correspondiente; no se consideran existentes solo por figurar aquí.
