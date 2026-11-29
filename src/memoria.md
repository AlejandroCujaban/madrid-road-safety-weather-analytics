# Predicción de Accidentes de Tráfico usando datos de Ayuntamiento

## 1. Descripción general del trabajo
El objetivo del proyecto es predecir los accidentes de tráfico en la ciudad de Madrid
a partir de los accidentes registrados por la Policía Municipal entre 2019 y 2026 y de
datos meteorológicos de dos fuentes: la red de estaciones del Ayuntamiento y AEMET.

Hemos abordado el problema de dos formas complementarias:

- **Clasificación:** estimar la probabilidad de que haya al menos un accidente en un
  distrito durante una hora concreta (sí o no).
- **Recuento:** estimar cuántos accidentes se esperan en un distrito durante una hora
  o un día.

Por último, queremos probar técnicas de *online machine learning* con los
experimentos por hora. Para ello usaremos los datos de 2026, que no se han utilizado
ni para entrenar ni para elegir los modelos. Reproduciremos los registros de 2026 en
orden cronológico como si llegaran en tiempo real con Structured Streaming. Así, un
modelo online podrá actualizarse con cada hora nueva, y lo compararemos con los
modelos entrenados de una sola vez con 2019–2024.

## 2. Motivo por el que se ha elegido
> **Pendiente de redactar por el equipo.** Ideas propuestas, a revisar:

- Los accidentes de tráfico son un problema real de seguridad vial, y saber cuándo y
  dónde hay más riesgo puede ayudar a organizar los recursos de la Policía Municipal
  o los servicios de emergencia.
- La intuición de que la lluvia aumenta los accidentes es muy extendida; queríamos
  comprobar con datos cuánto aporta realmente la meteorología.
- Los datos son abiertos (Ayuntamiento de Madrid y AEMET) y cubren varios años con
  detalle horario, lo que da un volumen adecuado para trabajar con Spark.

## 3. Datos usados y análisis de los mismos

### 3.1 Fuentes y tamaño

| Fuente | Contenido | Volumen |
|---|---|---|
| Accidentes (Policía Municipal) | Una fila por persona implicada, de enero de 2019 a agosto de 2026 | 355.639 filas, 151.716 expedientes |
| Meteorología horaria (Ayuntamiento) | Una fila por estación, magnitud y día, con 24 columnas horarias y sus banderas de validez | 238.459 filas de 26 estaciones |
| Climatología diaria (AEMET) | Descargada con la API de AEMET OpenData para las estaciones situadas dentro del municipio | 5 estaciones, 13.822 registros estación-día |

La tabla final de trabajo (panel distrito-hora) tiene 1.411.179 filas.

### 3.2 Calidad y necesidad de preprocesamiento

- **Accidentes repetidos por persona.** Un mismo accidente aparece tantas veces como
  personas implicadas, así que hay que consolidarlo a una fila por expediente.
- **Solo hay registros de accidentes.** Las horas sin accidente no aparecen en los
  datos y hay que generarlas para poder entrenar.
- **Cambios de hora.** Las horas no incluyen el desfase horario, por lo que la hora
  repetida de octubre es ambigua.
- **Cobertura meteorológica incompleta.** Solo 15 de los 21 distritos tienen una
  estación municipal, y faltan meses completos (julio de 2019, abril de 2022, mayo
  y agosto de 2024). Solo el 68 % de los accidentes tiene alguna medición
  meteorológica.
- **AEMET.** Solo 5 estaciones están dentro del municipio y los datos son diarios,
  no horarios.
- **Valores erróneos.** Hay mediciones contradictorias, valores imposibles y celdas
  con errores de hoja de cálculo (`#¡VALOR!`) en algunas coordenadas.
- **2026 es parcial:** los accidentes llegan hasta el 31 de agosto.

El análisis exploratorio completo está en `reports/eda/ayuntamiento/eda.html` y
`reports/eda/aemet/eda.html`.

## 4. Descripción del procesamiento realizado

### 4.1 Accidentes: de personas a expedientes

- **Una fila por accidente.** Se agrupan por `num_expediente`; si un campo tiene
  valores distintos dentro del mismo expediente, se deja como nulo en lugar de
  elegir uno.
- **Zona horaria.** Todas las horas se interpretan en Europe/Madrid. En el cambio de
  hora de octubre la hora repetida se conserva dos veces, y un accidente sin
  información para distinguirlas se asigna a la primera. En marzo, la hora que no
  existe se omite.
- **Expedientes descartados.** Cuatro expedientes no tienen distrito y se cuentan
  aparte en lugar de asignarlos a un distrito arbitrario.

### 4.2 Meteorología municipal

- **De columnas a filas.** Las columnas `H01`–`H24` se transforman en una fila por
  estación, magnitud y hora, y solo se conservan las mediciones marcadas como
  válidas (`V`).
- **Limpieza.** Se eliminan las mediciones contradictorias de la misma estación,
  hora y magnitud.
- **Asignación a distritos.** Cada estación se asigna a un distrito
  (`config/districts.json`) y se calcula la media por distrito y hora. La dirección
  del viento usa una media circular.
- **Huecos.** Un dato ausente se mantiene como ausente: no se interpreta como
  "no llovió".

### 4.3 Panel distrito-hora

Es la tabla sobre la que se entrenan todos los modelos.

- **Una fila por distrito y hora** desde el 1 de enero de 2019 hasta el 31 de agosto
  de 2026.
- **Horas sin accidente.** Por decisión del equipo, una hora sin accidente
  registrado cuenta como cero accidentes (`label = 0`).
- **Meteorología en todas las horas.** La meteorología se une desde su propia
  fuente, de modo que también las horas sin accidente tienen datos meteorológicos.
- **Comprobaciones automáticas.** Si una unión duplica filas, pierde accidentes
  (la suma del panel debe coincidir con los expedientes) o deja una clave
  distrito-hora repetida, el script falla y no publica el resultado.

### 4.4 AEMET

- **Selección de estaciones.** Con la cartografía oficial de distritos se eligen
  las estaciones de AEMET cuyas coordenadas caen dentro del municipio. Son cinco,
  en los distritos 3, 8, 9, 10 y 21.
- **Panel diario.** Media por distrito y día. Los valores `Ip` (lluvia inapreciable)
  y `Acum` se conservan como nulos con un indicador, nunca como cero.
- **Panel horario.** AEMET solo publica datos diarios, así que la lluvia horaria se
  reconstruye a partir de la hora de máxima intensidad de cada día.

### 4.5 Preparación para los modelos

- **Datos ausentes y valores imposibles.** Los valores fuera de un rango físico
  (por ejemplo, humedad mayor que 100 %) se tratan como ausentes. Las ausencias se
  imputan con la media o la mediana de 2019–2024 y se añade una columna que indica
  si el dato existía, para que el modelo distinga un valor real de uno imputado.
- **Calendario.** Hora, día de la semana, mes y, en los modelos de recuento,
  festivos de Madrid.
- **Historial de accidentes** (modelos de recuento). Accidentes de la hora
  anterior, de la misma hora del día y la semana anteriores, y medias de los
  últimos días. Solo se usa información anterior a la hora que se predice.
- **COVID.** En los modelos de recuento se excluye del entrenamiento el periodo de
  marzo de 2020 a junio de 2021, porque el tráfico fue anómalo.
- **Separación temporal.** Entrenamiento con 2019–2024, validación con 2025 y
  2026 reservado para la evaluación final y la demostración con streaming.

### 4.6 Modelos entrenados (Spark ML)

- **Clasificación:** referencia de frecuencia histórica, regresión logística,
  Random Forest y Gradient Boosted Trees, sin y con meteorología.
- **Recuento:** regresión lineal, GLM Poisson, árbol de decisión, Random Forest y
  Gradient Boosted Trees, sin meteorología, con meteorología municipal y con AEMET,
  del mismo periodo y del anterior.
- Para comparar ambos enfoques, el número esperado de accidentes λ se convierte en
  la probabilidad de al menos un accidente, P(≥1) = 1 − e^(−λ), y se evalúa con las
  mismas métricas y el mismo umbral.

## 5. Presentación de resultados

### 5.1 Comparación conjunta por distrito y hora (validación 2025)

183.960 casillas distrito-hora. Un PR-AUC mayor es mejor; un Brier menor es mejor.

| Posición | Modelo | Enfoque | PR-AUC | Brier |
|---|---|---|---|---|
| 1 | GLM Poisson + meteorología municipal de la misma hora | Recuento | 0,2024 | 0,0913 |
| 2 | GLM Poisson sin meteorología | Recuento | 0,2018 | 0,0913 |
| 5 | Gradient Boosted Trees + meteorología | Clasificación | 0,1985 | 0,0916 |
| 9 | Frecuencia histórica (referencia) | Clasificación | 0,1919 | 0,0919 |

Tabla completa: `reports/comparacion_entrenamientos.csv`.

### 5.2 Accidentes por día en toda la ciudad (evaluación 2026)

Error medio absoluto en número de accidentes por día (la ciudad tiene unos 60 al día).

| Modelo | Error medio por día |
|---|---|
| Referencia: media de los 28 días anteriores | 10,9 |
| GLM Poisson diario sin meteorología | 7,5 |
| GLM Poisson diario + meteorología municipal del mismo día | 7,2 |
| GLM Poisson diario + AEMET del mismo día | 7,3 |
| GLM Poisson horario, sumando las 24 horas | 6,5–6,6 |

## 6. Análisis del trabajo

- **El historial reciente es lo que más aporta.** Los modelos de recuento ganan
  sobre todo porque usan los accidentes de las horas y días anteriores, algo que
  los clasificadores no utilizan.
- **La meteorología aporta poco.** Mejora ligeramente las predicciones diarias
  (de 7,5 a 7,2 accidentes de error), pero casi nada por hora. Además, la
  meteorología del mismo día o de la misma hora solo es válida en un análisis
  retrospectivo: al hacer una predicción anticipada todavía no se conoce. Con la
  meteorología del día anterior la mejora desaparece.
- **Las diferencias entre los mejores modelos son pequeñas** y no hemos calculado
  intervalos de confianza, por lo que no se puede afirmar que sean significativas.
- **Predecir una hora concreta es difícil.** Solo el 9,6 % de las horas tiene algún
  accidente; un PR-AUC de 0,20 duplica el de una predicción al azar, pero sigue
  siendo bajo.
- **Un modelo sencillo es suficiente.** El GLM Poisson fue el mejor en validación
  en todas las ejecuciones, por delante de los modelos de árboles.

## 7. Dificultades encontradas y cómo se han resuelto

| Dificultad | Solución |
|---|---|
| Cada accidente aparecía una vez por persona implicada | Consolidación a una fila por expediente |
| Los datos solo contienen horas con accidente | Panel completo distrito-hora con ceros en las horas sin accidente |
| Hora repetida en el cambio de hora de octubre | Instantes absolutos y asignación documentada a la primera ocurrencia |
| Distritos sin estación y meses sin datos meteorológicos | Imputación con una columna indicadora; en los recuentos horarios, estación más cercana |
| La API de AEMET daba timeouts y solo ofrece datos diarios | Descarga por bloques con reintentos y caché; reconstrucción de la lluvia horaria |
| Celdas con `#¡VALOR!` que rompían la lectura en Spark | Conversión tolerante que las trata como ausentes |
| El tráfico anómalo del COVID | Exclusión de marzo de 2020 a junio de 2021 en el entrenamiento de los recuentos |
| Comparar modelos de recuento con clasificadores | Conversión de λ a P(≥1) y evaluación con las mismas métricas y umbral |
| Dos versiones del código desarrolladas por separado | Integración en la misma estructura de scripts por fases y una tabla comparativa común |

## 8. Conclusiones y aspectos que se podrían mejorar en el futuro

### Conclusiones
- Es posible estimar el número de accidentes diarios de Madrid con un error medio
  de unos 7 accidentes sobre unos 60, frente a casi 11 de la referencia.
- El factor más útil es el historial reciente de accidentes; la meteorología añade
  una mejora pequeña y solo cuando se conoce la del mismo periodo.

### Mejoras futuras
- **Online machine learning** con la reproducción de 2026 en streaming, comparando
  modelos que se actualizan con cada hora con los modelos entrenados una sola vez.
- **Usar previsiones meteorológicas** en lugar de observaciones, para que la
  predicción anticipada sea realista.
- **Completar los huecos de la meteorología municipal** con datos de AEMET.
- **Incorporar el modelo de recuento al streaming**, que ahora usa el GBT de
  clasificación.
- **Calcular intervalos de confianza** para saber si las diferencias entre modelos
  son significativas.
