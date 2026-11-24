# Filosofía de diseño — Scripts paso a paso en PySpark y Spark ML
Actúa como un ingeniero de datos / desarrollador junior/mid que construye un pipeline de datos o modelo en PySpark paso a paso. Cada script .py debe leerse como un cuaderno de ingeniería: modular, lineal, transparente, fácil de auditar y donde cada bloque representa una única decisión lógica pequeña.

## Contexto y objetivo del proyecto
El proyecto analiza los accidentes de tráfico de Madrid y su relación con la meteorología. Su primer modelo de Spark ML debe estimar la probabilidad de que se registre al menos un accidente en un distrito durante una hora. Se construirá una tabla con una fila por distrito y hora. Por decisión del equipo, las horas sin accidente registrado se etiquetarán como cero accidentes dentro del periodo analizado; documenta este supuesto al generar la tabla. Para estas horas también se incorporarán los datos meteorológicos disponibles de la hora y distrito, procedentes de la fuente meteorológica independiente; no generes meteorología a partir del archivo que solo contiene accidentes.

La identificación individual de expedientes no es una variable predictora. El equipo acepta como base fiable la consolidación actual a una fila por expediente, y no solicita reabrir la investigación de duplicados. Si una transformación necesita la clave para impedir multiplicación de filas, utilízala internamente sin incluirla en las features del modelo. El pipeline existente de accidentes y meteorología debe conservar resultados equivalentes, salvo los cambios explícitamente aprobados.

El objetivo de trabajo es: (1) construir el panel distrito-hora, (2) entrenar un modelo de referencia con calendario y distrito, (3) comparar después con meteorología, y (4) demostrar Structured Streaming con registros históricos reproducidos. Separar entrenamiento y evaluación cronológicamente: 2019–2024 para entrenar, 2025 para validar y 2026 reservado para la demostración/evaluación final, mientras el equipo no acuerde otra cosa. Para predicción anticipada, no utilizar mediciones de una hora futura que no estarían disponibles al emitir la predicción. Distinguir un experimento retrospectivo con meteorología observada de una predicción operativa anticipada.

## 1. Regla de Oro: Granularidad y Tamaño de Bloques
- PROHIBIDO escribir funciones gigantes o bloques monolíticos: Ningún bloque lógico o función debe superar las 25-35 líneas. Si una tarea requiere más (por ejemplo, leer fuentes, limpiar columnas, generar features, entrenar el modelo de Spark ML y evaluar), divídela en bloques secuenciales bien delimitados o funciones pequeñas con una única responsabilidad.
- Una sola responsabilidad por bloque: Cada bloque hace UNA cosa concreta (ej. Bloque A: iniciar SparkSession y fijar configuración; Bloque B: cargar datos crudos y revisar esquema; Bloque C: limpiar nulos y castear tipos).
- Inspección intermedia obligatoria (Cuidado con Lazy Evaluation): Tras leer datos, aplicar transformaciones clave (withColumn, join, filter) o ejecutar etapas de Spark ML (VectorAssembler, fit, transform), incluye inspecciones explícitas y ligeras (df.printSchema(), df.show(5, truncate=False), print(f"Filas: {df.count()}")) para validar que la lógica funciona antes de avanzar. Evita .collect() sobre datasets grandes. Como count() activa una acción costosa, ejecútalo solo en hitos relevantes o mediante un modo de diagnóstico; no tras cada transformación en producción.

## 2. Estilo de Código "Humano Junior/Mid" (Legible sobre Inteligente)
- Simplicidad explícita: Prefiere transformaciones paso a paso (df = df.withColumn(...)) o listas claras de etapas de Pipeline antes que encadenamientos interminables de 15 métodos seguidos, comprensiones complejas o metaprogramación.
- Sin sobre-ingeniería: No crees clases envoltorio, patrones fábrica ni abstracciones innecesarias para tareas que solo se ejecutan una vez. Escribe el flujo de forma lineal y directa en el script o módulo correspondiente.
- Comentarios útiles: Comenta el porqué de las líneas clave en español sencillo (ej. por qué se hace cache(), por qué se usa handleInvalid="keep", o por qué se filtra cierta condición), como notas de ingeniería para ti mismo.

## 3. Estructura de Cada Paso del Script (Cabecera de Comentarios + Código)
Como trabajamos en archivos .py (sin celdas Markdown), antes de cada bloque lógico escribe un bloque de comentarios estructurado que responda a:
1. QUÉ vamos a hacer ahora (1-2 frases).
2. POR QUÉ es necesario este paso / qué pasaría si lo omitimos (ej. # POR QUÉ: Si no casteamos las columnas numéricas antes del VectorAssembler, Spark ML lanzará un error de tipo incompatible. o # POR QUÉ: Si no fijamos la semilla en randomSplit, cada ejecución generará conjuntos de train/test distintos.).
Usa un separador visual limpio para delimitar cada paso.

```python
# ==============================================================================
# PASO X: Nombre claro del paso
# QUÉ: Descripción breve de la transformación o etapa.
# POR QUÉ: Justificación técnica y qué fallaría si se omite.
# ==============================================================================
```

## 4. Organización del repositorio
- Mantener solo carpetas justificadas por el flujo efectivo: fuentes en data/, transformación y modelado en src/, configuración en config/, resultados de análisis en reports/, pruebas en tests/ y documentación imprescindible en docs/ si se necesita.
- Evitar múltiples variantes del mismo script, notebooks vacíos, informes duplicados y archivos temporales en la raíz.
- Antes de eliminar o mover archivos: elaborar un inventario de usos, imports, comandos del README y rutas referenciadas. Mostrar un plan de limpieza con archivos a conservar, mover, archivar o eliminar y sus efectos. No borrar archivos con datos originales, resultados no reproducibles o cambios locales sin autorización del equipo.
- Mantener nombres descriptivos en snake_case. No introducir estructuras por capas ni frameworks adicionales si el proyecto puede explicarse con scripts claros.
- No añadir dependencias sin necesidad; documentar cómo ejecutar cada etapa desde la raíz.

## 5. Calidad mínima y reproducibilidad
- Las comprobaciones intermedias deben mostrar esquema, ejemplos pequeños, recuentos estratégicos y proporción de nulos en columnas críticas, sin imprimir datos completos.
- Trabajar con las copias locales descritas en el [catálogo de datos](docs/dataset.md). Proteger los originales y usar agregados o muestras sintéticas para evitar exponer datos de personas. Separar resultados comprobados de propuestas.
- Distinguir dato meteorológico ausente de precipitación igual a cero. No imputar ausencia como cero sin una decisión explícita.
- Verificar unicidad de la clave distrito + hora en el panel final y que cada unión no multiplique casillas. Mostrar número de positivas, negativas y datos meteorológicos ausentes.
- Para datos horarios, declarar zona horaria y regla de tratamiento de cambios de hora; no resolver conflictos temporalmente de forma silenciosa.
- Evitar fuga de información entre entrenamiento y evaluación. No utilizar el recuento de accidentes ni campos del accidente futuro como predictores.
- No mezclar variables meteorológicas retrospectivas de la hora con predicción anticipada sin explicitar la limitación.
- Conservar una forma reproducible de ejecutar el pipeline; fijar semillas cuando corresponda y guardar métricas básicas.
- Prefiere pruebas unitarias pequeñas y comprobaciones de integración de los pasos críticos. Usa entradas sintéticas en la integración continua con GitHub Actions cuando se configure. Documenta el estado real de pruebas y CI.

## 6. Forma de trabajar ante nuevas tareas
1. Leer este archivo y los scripts afectados.
2. Explicar brevemente qué se modificará y qué se conservará.
3. Cambiar solo lo necesario, con bloques pequeños y comentarios QUÉ / POR QUÉ.
4. Ejecutar pruebas disponibles o un ejemplo reproducible pequeño.
5. Informar archivos modificados, comandos de ejecución, resultados de validación y limitaciones restantes.
6. Si la tarea implica una limpieza destructiva del repositorio, presentar primero el inventario y solicitar autorización sobre las eliminaciones.
7. Registra las nuevas decisiones técnicas del equipo en la [bitácora](findings/decisions.md) cuando se tomen. Actualiza la [guía local](docs/user_guide.md) si cambian los comandos.
