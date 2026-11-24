# Predicción de accidentes y meteorología en Madrid

Proyecto académico para estimar la probabilidad de que se registre al menos un accidente de tráfico en un distrito de Madrid durante una hora. Usa los datos de accidentes de la Policía Municipal y las mediciones horarias y el catálogo de estaciones de la red meteorológica del Ayuntamiento de Madrid.

## Funcionamiento y estado

- **Implementado.** El pipeline batch de Python y PySpark consolida los accidentes y genera un CSV con meteorología por distrito y hora cuando hay mediciones. También existen un validador de cobertura del CSV y un informe EDA interactivo que se genera con `python src/eda.py`.
- **Implementado.** El panel distrito-hora incluye ceros cuando no haya accidentes registrados en el periodo analizado. El panel incorpora mediciones de la fuente meteorológica independiente incluso en horas sin accidentes.
- **Implementado.** Spark ML compara una regresión de distrito y calendario, su variante meteorológica y una referencia de frecuencia histórica. Las observaciones de la propia hora sirven para un análisis retrospectivo. La predicción anticipada requiere información disponible al emitirla. [Comparación de 2025](reports/comparacion_meteorologia_2025.md)
- **Implementado y probado con datos sintéticos.** Structured Streaming reproduce datos históricos de 2026 con predicciones de GBT_A, checkpoints y evaluación. La ejecución manual del paso 05 con el artefacto actual queda pendiente. La partición prevista es 2019–2024 para entrenamiento, 2025 para validación y 2026 para demostración y evaluación final.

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
