# ¿Mejora la meteorología la estimación de accidentes por distrito y hora?

En 2025, añadir meteorología a la regresión de distrito y calendario elevó la PR-AUC en 0,000120. El Brier empeoró en 0,000004 y se detectaron 48 franjas positivas menos. La frecuencia histórica obtuvo la mayor PR-AUC y el menor Brier de las tres estimaciones.

| Modelo | PR-AUC ↑ | Brier ↓ | Precisión | Detección (recall) | F1 | Positivas detectadas | Falsos positivos |
|---|---:|---:|---:|---:|---:|---:|---:|
| Frecuencia histórica | 0,191899 | 0,091941 | 16,76 % | 69,50 % | 0,270085 | 13.741 | 68.240 |
| Regresión con distrito y calendario | 0,191454 | 0,092115 | 16,60 % | 71,29 % | 0,269274 | 14.095 | 70.822 |
| Misma regresión con meteorología | 0,191574 | 0,092119 | 16,61 % | 71,04 % | 0,269316 | 14.047 | 70.497 |

Las tres filas corresponden a las mismas **183.960** combinaciones de distrito e instante, con etiquetas idénticas. En **19.772** se registró al menos un accidente y en **164.188** se registraron cero. La detección cuenta franjas positivas, aunque una franja pueda contener varios accidentes. El umbral de las tres estimaciones fue la frecuencia de positivos de 2019–2024 (9,6036 %). Se reservó 2026 para evaluación final.

Frente a la frecuencia histórica, la regresión meteorológica detectó 306 franjas positivas más y generó 2.257 falsos positivos adicionales. La comparación entre las dos regresiones aísla el cambio de entradas. En esa comparación, añadir meteorología también redujo los falsos positivos en 325. Las métricas de 2025 aportan poca evidencia de una mejora predictiva general.

El modelo utiliza temperatura, precipitación, humedad y velocidad del viento medidas durante la hora objetivo. La media válida del entrenamiento y un indicador distinguen ausencias y ceros observados. En validación quedaron ausentes o fuera de rango 55.117 temperaturas, 114.988 precipitaciones, 55.246 humedades y 106.442 velocidades del viento. Los resultados describen el valor conjunto de las mediciones y de su disponibilidad en esta red. Una predicción anticipada requeriría evaluar datos disponibles en el instante de emisión.

El comando de fase 3 regenera la tabla, las métricas completas y las predicciones emparejadas. [Guía local](../docs/user_guide.md#comparar-el-modelo-meteorológico-con-las-referencias-de-2025)
