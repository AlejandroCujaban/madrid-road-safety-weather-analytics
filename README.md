# Predicción de accidentes y meteorología en Madrid

Proyecto académico para estimar la probabilidad de que se registre al menos un accidente de tráfico en un distrito de Madrid durante una hora. Usa los datos de accidentes de la Policía Municipal y las mediciones horarias y el catálogo de estaciones de la red meteorológica del Ayuntamiento de Madrid.

## Funcionamiento y estado

- **Implementado.** El pipeline batch de Python y PySpark consolida los accidentes y genera un CSV con meteorología por distrito y hora cuando hay mediciones. También existen un validador de cobertura del CSV y dos informes EDA independientes que se generan con `python src/eda_ayuntamiento.py` y `python src/eda_aemet.py`.
- **Implementado.** El panel distrito-hora incluye ceros cuando no haya accidentes registrados en el periodo analizado. El panel incorpora mediciones de la fuente meteorológica independiente incluso en horas sin accidentes.
- **Implementado.** Spark ML compara una regresión de distrito y calendario, su variante meteorológica y una referencia de frecuencia histórica. Las observaciones de la propia hora sirven para un análisis retrospectivo. La predicción anticipada requiere información disponible al emitirla. [Comparación de 2025](reports/comparacion_entrenamientos.csv)
- **Implementado y probado con datos sintéticos.** Structured Streaming reproduce datos históricos de 2026 con predicciones de GBT_A, checkpoints y evaluación. La ejecución manual del paso 05 con el artefacto actual queda pendiente. La partición prevista es 2019–2024 para entrenamiento, 2025 para validación y 2026 para demostración y evaluación final.

- **Rama opcional implementada.** Los pasos 01.2, 01.3 y 02.2 preparan un dataset diario independiente de AEMET, limitado a estaciones dentro del municipio de Madrid. 02.3 prepara todas las horas de 2019–2026 para los cinco distritos cubiertos y reconstruye la lluvia durante tres franjas alrededor del pico UTC. Conserva los campos de fuente y documenta los supuestos en calidad.csv y calidad.json. 03.2 entrena la base por estación y 04.2, 04.4 y 04.6 entrenan con meteorología AEMET. [Guía de ejecución](docs/user_guide.md).

- **Implementado.** Modelos de recuento (pasos 03.5, 03.6 y 04.7–04.10) que predicen cuántos accidentes habrá por distrito y día o por distrito y hora, con y sin meteorología municipal o AEMET. Usan el mismo panel 02.1; los horarios se comparan con los clasificadores convirtiendo la tasa predicha en P(≥1 accidente). [Guía](docs/user_guide.md#modelos-de-recuento-de-las-fases-03-y-04)

Cada entrenamiento de las fases 03 y 04 actualiza la tabla con su dataset, muestra y métricas de validación. [Comparación de entrenamientos](reports/comparacion_entrenamientos.csv)

## Estructura

| Ruta | Contenido |
|---|---|
| `data/` | CSV originales y salida procesada local |
| `src/` | Preparación de datos, análisis exploratorio, modelos Spark ML y reproducción con Structured Streaming |
| `config/` | Catálogo de distritos y asignación de estaciones |
| `reports/` | Resultados del análisis exploratorio y comprobaciones de datos |
| `docs/` y `findings/` | Documentación de trabajo y bitácora |

## Documentación

- [Guía de ejecución local](docs/user_guide.md)
- [Catálogo de datos](docs/dataset.md)
- [Hoja de ruta](docs/roadmap.md)
- [Guía de desarrollo](AGENTS.md)
- [Bitácora de decisiones](findings/decisions.md)

Los informes están en [EDA Ayuntamiento](reports/eda/ayuntamiento/eda.html) y [EDA AEMET](reports/eda/aemet/eda.html). Cada carpeta incluye los resúmenes CSV y JSON de su fuente.
