# Árboles para estimar accidentes por distrito y hora en Madrid

**Resultado.** GBT-A y GBT-B superaron a las dos regresiones y a la frecuencia histórica en PR-AUC, Brier, precisión y detección durante 2025. GBT-B obtuvo la mayor PR-AUC y el menor Brier. Para una demostración anticipada recomendamos GBT-A, que solo necesita el distrito y el calendario de la hora objetivo.

## Evaluación final de 2025

Se verificaron 183.960 claves únicas de distrito e instante, 19.772 positivas y 164.188 negativas. La unión completa incluyó la etiqueta y el panel de evaluación. Cada casilla contó con siete probabilidades válidas y las métricas previas se reprodujeron a partir de las predicciones guardadas. Una detección corresponde a una franja con al menos un accidente registrado. Se usó el umbral común de 0,09603645290232882.

A usa distrito y calendario. B incorpora además meteorología observada e indicadores de ausencia. VP, FP, VN y FN son los recuentos de la matriz de confusión.

| Modelo | PR-AUC ↑ | ROC-AUC ↑ | Brier ↓ | Precisión | Recall | F1 | Accuracy | VP | FP | VN | FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Frecuencia histórica | 0,191899 | 0,690955 | 0,091941 | 16,76 % | 69,50 % | 0,2701 | 59,63 % | 13.741 | 68.240 | 95.948 | 6.031 |
| Logística A | 0,191454 | 0,686258 | 0,092115 | 16,60 % | 71,29 % | 0,2693 | 58,42 % | 14.095 | 70.822 | 93.366 | 5.677 |
| Logística B | 0,191574 | 0,686124 | 0,092119 | 16,62 % | 71,04 % | 0,2693 | 58,57 % | 14.047 | 70.497 | 93.691 | 5.725 |
| RF-A | 0,181574 | 0,677781 | 0,095619 | 15,75 % | 74,46 % | 0,2600 | 54,44 % | 14.723 | 78.771 | 85.417 | 5.049 |
| RF-B | 0,193548 | 0,692139 | 0,092166 | 16,55 % | 70,84 % | 0,2684 | 58,49 % | 14.006 | 70.600 | 93.588 | 5.766 |
| GBT-A | 0,197763 | 0,698107 | 0,091633 | 16,82 % | 72,37 % | 0,2730 | 58,57 % | 14.309 | 70.760 | 93.428 | 5.463 |
| GBT-B | 0,198454 | 0,698390 | 0,091614 | 16,83 % | 72,12 % | 0,2729 | 58,70 % | 14.259 | 70.458 | 93.730 | 5.513 |

## Selección temporal

Para limitar el cálculo local se probaron dos niveles de complejidad por familia y conjunto de variables. Se ajustó cada candidato con 920.304 filas de 2019–2023, se seleccionó por PR-AUC sobre 184.464 filas de 2024, con Brier como desempate, y se reajustaron los cuatro ganadores con 1.104.768 filas de 2019–2024. La semilla fue 42. Todos los pasos aprendidos, incluidas las medias de imputación, se ajustaron dentro del corte correspondiente. El umbral previamente fijado solo interviene en las métricas de clasificación.

| Variante | Árboles o iteraciones | Profundidad | PR-AUC 2024 | Brier 2024 | Seleccionada |
|---|---:|---:|---:|---:|---|
| RF-A | 50 | 5 | 0,102649 | 0,092173 |  |
| RF-A | 100 | 10 | 0,182783 | 0,091541 | Sí |
| RF-B | 50 | 5 | 0,154411 | 0,092016 |  |
| RF-B | 100 | 10 | 0,186042 | 0,088580 | Sí |
| GBT-A | 30 | 3 | 0,186498 | 0,088473 |  |
| GBT-A | 60 | 5 | 0,190029 | 0,088077 | Sí |
| GBT-B | 30 | 3 | 0,186498 | 0,088473 |  |
| GBT-B | 60 | 5 | 0,190427 | 0,088091 | Sí |

Distrito, hora, día de semana y mes entraron como índices nominales con metadatos de categoría. Así los árboles pueden dividir grupos de distritos u horas. En B se reutilizó la limpieza de fase 3 para temperatura, precipitación, humedad y viento, con media e indicador de ausencia por magnitud. Las mediciones de B corresponden a la hora evaluada. Las predicciones A pueden emitirse por adelantado. El instante absoluto y el calendario local de Europe/Madrid proceden del panel validado.

## Interpretación

| Variante frente a la frecuencia histórica | Δ PR-AUC | Δ Brier | Δ VP | Δ FP |
|---|---:|---:|---:|---:|
| RF-A | −0,010325 | +0,003678 | +982 | +10.531 |
| RF-B | +0,001649 | +0,000225 | +265 | +2.360 |
| GBT-A | +0,005864 | −0,000309 | +568 | +2.520 |
| GBT-B | +0,006555 | −0,000327 | +518 | +2.218 |

- **Frente a los tres enfoques anteriores.** Ambos GBT mejoraron la ordenación del riesgo y el error de probabilidad frente a la mejor referencia anterior, la frecuencia histórica. Al umbral común también detectaron más franjas que las dos regresiones. RF-A detectó más franjas que cualquier otro modelo, pero acumuló 78.771 falsas alertas y obtuvo el peor Brier. RF-B mejoró la PR-AUC histórica en 0,001649, con peor Brier. La frecuencia histórica generó la menor cantidad de falsas alertas.
- **Efecto de la meteorología.** De RF-A a RF-B la PR-AUC subió 0,011974 y el Brier bajó 0,003453. De GBT-A a GBT-B la PR-AUC subió 0,000691 y el Brier bajó aproximadamente 0,000019, con 50 detecciones y 302 falsas alertas menos. En logística el cambio fue de +0,000120 en PR-AUC y +0,000004 en Brier. La mayor ganancia numérica se dio en RF. Estos cambios incluyen el efecto de conocer la disponibilidad de las mediciones.
- **Estabilidad temporal.** Entre 2024 y 2025, la PR-AUC del RF-A seleccionado bajó de 0,182783 a 0,181574. La de RF-B y la de ambos GBT subieron. El Brier empeoró en los cuatro modelos. La prevalencia pasó del 10,26 % al 10,75 % y los modelos finales incorporaron otro año de entrenamiento. Un único corte por año limita la atribución al sobreajuste. Tampoco se estimaron intervalos de incertidumbre para las diferencias pequeñas.
- **Modelo para la demostración.** GBT-A gana 568 detecciones frente a la frecuencia histórica a cambio de 2.520 falsas alertas adicionales. Su F1 es el mayor de la comparación. GBT-B aporta una ventaja pequeña sobre GBT-A en PR-AUC y Brier y exige conocer mediciones de la hora objetivo. Recomendamos cargar GBT-A con el umbral fijado y conservar la frecuencia histórica como comparación de menor coste. La evaluación de 2026 sigue reservada.

Los cuatro pipelines, las predicciones por clave y las métricas completas de cada candidato quedaron en la salida local del experimento. [Guía de ejecución](../docs/user_guide.md#comparar-random-forest-y-gradient-boosted-trees)
