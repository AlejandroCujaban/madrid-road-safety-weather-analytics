# Informe final de EDA visual asistido por IA

Fecha: 5 de noviembre de 2026. Estado: análisis ejecutados; revisión del estudiante pendiente.

## 1. Objetivo, contexto y destinatarios

El proyecto académico estudia los accidentes registrados en Madrid y su relación con la meteorología, con el propósito de apoyar la planificación de seguridad vial. Como objetivos posteriores contempla un tablero, una evaluación predictiva por distrito y franja y una demostración de streaming. Sus destinatarios propuestos son equipos municipales de movilidad y planificación policial; las decisiones corresponden a profesionales. No se ha evaluado aquí la capacidad operativa ni predictiva del prototipo.

Este informe reúne el perfilado inicial, el estudio de distribuciones y el análisis descriptivo de relaciones solicitados por el estudiante. Su objetivo es evaluar qué permiten explorar los datos y qué problemas deben resolverse antes de responder las preguntas centrales del proyecto.

## 2. Datos: procedencia, cobertura, granularidad y diccionario

Se analizó `data/processed/accidentes_meteorologia_ordenado.csv`, con 151.716 filas y 12 columnas. El rango de fechas observado es del 01-01-2019 al 31-08-2026; esto no demuestra cobertura completa entre ambas fechas. SHA-256: `711ed9d9c845a056561dff678794a7b99a3f69fedb7f604714a44dcecb53548a`.

El [README](../README.md) describe la consolidación de registros de accidentes y su unión con mediciones meteorológicas agregadas por distrito y hora. La unidad efectiva de este análisis es **la fila del derivado**: el archivo no contiene `num_expediente`, de modo que no se ha verificado que cada fila identifique un accidente único. La fuente pública, la licencia y la cobertura efectiva siguen pendientes de contrastar. El README documenta cuatro meses meteorológicos ausentes y distritos sin estación; esas afirmaciones no se han comprobado independientemente en este análisis.

El archivo contiene fecha y hora; código y nombre de distrito; estado meteorológico registrado; y siete variables numéricas: velocidad y dirección del viento, temperatura, humedad relativa, presión barométrica, radiación solar y precipitación. El código de distrito es categórico. La dirección del viento es circular. Las unidades y la procedencia exacta de las mediciones deben verificarse en la documentación de origen. Véanse el [diccionario](../context/data_dictionary.md) y las [fuentes](../context/data_sources.md); esta última documentación presenta la meteorología independiente como pendiente, mientras que el README describe un pipeline integrado, diferencia que debe reconciliarse.

## 3. Calidad: incidencias y decisiones de preparación

Las comprobaciones se refieren al derivado, sin modificarlo. No hubo fechas ni horas que fallaran la conversión ensayada; los siete campos meteorológicos no presentaron valores no numéricos entre los no vacíos.

| Incidencia | Evidencia | Impacto y acción propuesta | Estado |
|---|---|---|---|
| Estado meteorológico vacío | 17.734 filas (11,69 %); otras 1.368 indican «Se desconoce» | Distinguir vacío de categoría desconocida; evaluar cobertura. | Pendiente |
| Meteorología externa vacía | Humedad 32,01 %, temperatura 34,13 %, viento 64,29–64,33 %, precipitación 69,85 %, presión 73,14 %, radiación 76,50 % | Las comparaciones usan distintas muestras y pueden estar sesgadas; estudiar cobertura por distrito y periodo. | Pendiente |
| Distrito ausente | 4 filas | Revisar su origen antes de agregar por distrito. | Pendiente |
| Extremos y rangos | Temperatura mínima −55; humedad de −25 a 408,67, con 11 valores fuera de 0–100; viento máximo 227,83; presión mínima 1 | Contrastar unidades y fuente; no eliminar automáticamente. | Pendiente |
| Filas idénticas en las columnas disponibles | 760 filas adicionales idénticas | No son necesariamente accidentes duplicados; verificar con expedientes originales. | Pendiente |

La regla de 1,5 rangos intercuartílicos es una señal de revisión, no una prueba de error. En precipitación ambos cuartiles son cero, por lo que clasifica todos los positivos como extremos; se evitó tratarlos como errores. Los nulos no se imputaron y los extremos no se eliminaron del análisis completo.

## 4. Preguntas e hipótesis exploradas

Se eligieron tres preguntas descriptivas preliminares porque conocer cobertura y calidad es necesario antes de estudiar asociaciones con accidentes:

1. ¿Qué variables y ausencias contiene el derivado y qué valores requieren revisión?
2. ¿Cómo se distribuyen las variables meteorológicas disponibles, incluidos ceros y extremos?
3. ¿Qué asociaciones descriptivas aparecen entre mediciones meteorológicas y cómo se relaciona la precipitación medida con el estado registrado?

No se ha contrastado ninguna de las hipótesis sustantivas [HYP-002 a HYP-005](../findings/hypotheses.md): distribución de accidentes por zona y franja, tipo de accidente según clima, recuentos por periodo y predicción. El derivado examinado no incluye tipo de accidente ni identificador; las preguntas de recuentos y predicción necesitan además periodos sin accidentes y cobertura meteorológica adecuada. La exposición al tráfico sería necesaria para comparar tasas.

## 5. Métodos, gráficos y evidencias reproducibles

Se usaron todas las filas disponibles de la versión identificada, sin muestreo. Para cada variable se excluyeron vacíos y valores no finitos; para cada correlación, solo se emplearon pares completos. Se calcularon percentiles, recuentos, coeficientes de Pearson y una comparación de sensibilidad entre la muestra completa y los pares dentro de P1–P99 de cada variable.

- [Barras de ausentes](eda/ausentes.svg) y [perfil detallado](eda/perfil_inicial.json): permiten comparar rápidamente la cobertura por columna.
- [Histogramas interactivos](eda/distribuciones_numericas.html) y [estadísticos](eda/distribuciones_numericas.json): muestran el rango completo y una vista de detalle P1–P99. La precipitación positiva tiene una vista propia por su concentración en cero; la dirección usa intervalos de 10 grados. Las vistas de detalle recortan extremos solo para visualizarlos mejor, no del conjunto completo.
- [Relaciones interactivas](eda/relaciones_iniciales.html) y [resultados](eda/relaciones_iniciales.json): la matriz de Pearson resume asociaciones lineales y muestra el tamaño de cada par; los mapas de densidad evitan la superposición de miles de puntos y muestran el número excluido de la vista P1–P99. Las barras presentan la proporción de precipitación positiva por categoría de estado registrado, con denominadores disponibles al pasar el cursor.

## 6. Hallazgos, incertidumbre y explicaciones alternativas

| Hallazgo descriptivo | Evidencia y alcance |
|---|---|
| La precipitación disponible se concentra en cero | 42.585 de 45.743 valores disponibles (93,1 %). No caracteriza periodos sin accidentes. |
| Temperatura y humedad presentan asociación inversa | Pearson −0,748 en 99.803 pares; −0,747 en 96.264 pares dentro de P1–P99 de ambas variables. |
| Temperatura y radiación presentan asociación positiva | Pearson 0,544 en 35.527 pares; 0,530 en la vista P1–P99 de ambas variables. |
| La asociación viento–presión es sensible a extremos | Pearson −0,794 en 40.546 pares; −0,262 en 39.469 pares dentro de P1–P99 de ambas variables. No debe interpretarse sin revisar los extremos. |
| El estado registrado y la precipitación no coinciden siempre | Precipitación positiva en 349/33.575 filas de «Despejado» y 1.602/3.005 de «Lluvia débil» con ambas variables disponibles. Son medidas distintas; diferencias espaciales y temporales son posibles explicaciones, no causas comprobadas. |

Pearson mide asociación lineal, no causalidad ni significación. Las observaciones no son necesariamente independientes: varias filas pueden compartir la misma medición de distrito y hora. La estacionalidad, la hora, el distrito, la asignación de estaciones y los valores extremos pueden afectar las relaciones. Los denominadores varían por ausencia; no se han calculado intervalos de confianza ni ajustado modelos. Los resultados no son tasas ni estimaciones del riesgo de accidente.

## 7. Propuestas de la IA y selección del estudiante

| Exploración | Origen y decisión verificable | Estado |
|---|---|---|
| Perfilado de calidad | La IA lo propuso en el resumen inicial; posteriormente el estudiante solicitó expresamente el perfilado. | Ejecutado; INS-001. |
| Distribuciones numéricas con Plotly | El estudiante las solicitó expresamente. | Ejecutado; INS-002. |
| Relaciones entre variables | El estudiante las solicitó expresamente; la IA eligió los métodos y contrastes descritos. | Ejecutado; INS-003. |
| Recuentos por distrito y periodo; tipos de accidente según clima; análisis con meteorología para periodos sin accidentes; gravedad | Propuestas por la IA en el resumen inicial. No consta selección explícita para ejecutarlas ni rechazo por el estudiante. | No ejecutadas. |

Las decisiones técnicas documentadas son propuestas o elecciones de la IA dentro de las solicitudes del estudiante; no debe atribuirse al estudiante una aprobación explícita de cada gráfico o parámetro. La orden inicial de aplazar el análisis fue sustituida por solicitudes posteriores de ejecución.

## 8. Reflexión crítica sobre la contribución y los errores de la IA

La IA preparó código y visualizaciones reproducibles, calculó las cifras y documentó limitaciones. El estudiante definió el ritmo y seleccionó los análisis. La comprobación de sensibilidad evidencia por qué una correlación aparentemente fuerte no debe aceptarse sin examinar extremos.

El primer resumen se basó en documentación que no estaba completamente sincronizada sobre la disponibilidad de meteorología; se identificó después el archivo integrado local. Además, los registros de decisiones DEC-003 a DEC-005 sitúan justificaciones técnicas bajo «Justificación del estudiante», aunque fueron elecciones de la IA: la tabla anterior aclara esa atribución. No se dispone de una revisión independiente del código, de las uniones originales ni de la exactitud de los sensores. La IA no debe presentar los análisis ejecutados como hipótesis validadas ni suplir la revisión humana.

## 9. Conclusiones y trabajo futuro

El dataset integrado permite una exploración descriptiva inicial, pero las ausencias, la posible influencia de extremos y la falta del identificador en el derivado limitan las conclusiones. El análisis realizado aún no responde si la meteorología modifica el riesgo de accidentes ni evalúa predicciones.

Queda propuesto, sujeto a selección del estudiante: comprobar unidades y extremos en las fuentes; auditar cobertura y uniones por distrito y tiempo; construir y validar una tabla con identificador de accidente; y, para analizar recuentos o predicción, completar periodos sin accidentes y considerar datos de exposición. Estas acciones no se han ejecutado.

## 10. Anexo: reproducibilidad y registro

- Código: [perfilado](../src/perfilado_inicial.py), [distribuciones](../src/distribuciones_numericas.py) y [relaciones](../src/relaciones_iniciales.py). Ejecutar desde la raíz del proyecto con un entorno que tenga las dependencias indicadas:

  ```bash
  python src/perfilado_inicial.py
  python src/distribuciones_numericas.py
  python src/relaciones_iniciales.py
  ```

  Los scripts leen el archivo integrado indicado y escriben artefactos en `reports/eda/`; no modifican el CSV de entrada. Si el archivo de datos cambia, comprobar de nuevo su SHA-256 y volver a generar los resultados. Los datos locales están excluidos de Git según el README.
- Entorno observado: Python 3.10.12, NumPy 2.2.6, pandas 2.3.3 y Plotly 7.1.0. Los HTML de Plotly incluyen la biblioteca para consulta local.
- Bitácora: [hipótesis](../findings/hypotheses.md), [hallazgos](../findings/insights.md) y [decisiones](../findings/decisions.md).
- El resumen de interacción de la sección 7 procede del chat disponible; no es una transcripción literal íntegra. Si se exige una transcripción verificable, debe adjuntarse una exportación del chat.
