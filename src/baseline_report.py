"""Explicaciones breves dentro de las métricas del modelo base."""


# ==============================================================================
# PASO 1: Describir las medidas sin cambiar sus valores
# QUÉ: Añadir un glosario técnico breve al mismo JSON.
# POR QUÉ: Las métricas numéricas siguen siendo utilizables por otros scripts.
# ==============================================================================
def metric_definitions():
    return {
        "precision": "Precision: proporción de alertas acertadas, TP/(TP+FP). Mide fiabilidad de las alertas; mayor es mejor.",
        "recall": "Recall o sensibilidad: proporción de franjas con accidentes detectadas, TP/(TP+FN). Mide cobertura; mayor es mejor.",
        "f1": "F1-score: media armónica de precision y recall. Resume su equilibrio; mayor es mejor.",
        "pr_auc": "PR-AUC: área bajo la curva precision-recall al variar el umbral. Evalúa la ordenación del riesgo con clases desbalanceadas; mayor es mejor.",
        "brier": "Brier score: media de (probabilidad - etiqueta)². Evalúa el error de las probabilidades; menor es mejor, cero es perfecto.",
        "matriz_confusion": "Confusion matrix: TP=accidentes detectados; FP=falsas alarmas; TN=ausencias acertadas; FN=accidentes omitidos. Cuenta franjas distrito-hora, no accidentes individuales.",
        "calibracion": "Calibration: compara probabilidad media y frecuencia observada por tramo de 0,1. Cuanto más próximas, mejor calibración; tramo 0=[0,0.1), último=[0.9,1].",
        "umbral": "Decision threshold: frecuencia positiva de entrenamiento. Se predice 1 si p > umbral; no se ajusta con 2025.",
        "total_iterations": "Total iterations: iteraciones realizadas por el optimizador. No mide calidad predictiva.",
        "objective_history": "Objective history: pérdida logística regularizada por paso del optimizador. Su descenso indica progreso del ajuste, no generalización.",
        "max_iter": "maxIter: límite de iteraciones. Alcanzarlo requiere revisar el ajuste.",
        "reg_param": "regParam: intensidad de regularización para limitar coeficientes grandes.",
    }


# ==============================================================================
# PASO 1.1: Resumir un modelo frente a referencias evaluadas en la misma muestra
# QUÉ: Dar una lectura de alertas y diferencias de PR-AUC y Brier.
# POR QUÉ: Distinguir mejora de detección de mejora de probabilidades.
# ==============================================================================
def model_summary(results, name):
    current = results[name]
    differences = {}
    for reference, values in results.items():
        if reference != name:
            differences[reference] = {
                'delta_pr_auc': current['pr_auc'] - values['pr_auc'],
                'delta_brier': current['brier'] - values['brier'],
            }
    return {
        'lectura': (f"De cada 100 alertas, {100*current['precision']:.2f} aciertan; "
                    f"de cada 100 franjas con accidentes, detecta {100*current['recall']:.2f}."),
        'diferencias_modelo_menos_referencia': differences,
        'interpretacion': 'Delta PR-AUC positivo y delta Brier negativo favorecen este modelo. Comparación descriptiva sin intervalos de confianza.',
    }


# ==============================================================================
# PASO 2: Hacer explícito el periodo y resumir la validación
# QUÉ: Enumerar todos los años y explicar los resultados de la regresión.
# POR QUÉ: [2019, 2024] representa límites inclusivos, no solo dos años.
# ==============================================================================
def explain_metrics(metrics):
    first, last = metrics['entrenamiento']
    metrics['anios_entrenamiento'] = list(range(first, last + 1))
    metrics['periodos'] = {
        'entrenamiento': f'Desde {first} hasta {last}, ambos incluidos: {last-first+1} años.',
        'validacion': metrics['validacion'],
        'reserva_final': 2026,
    }
    metrics['explicaciones'] = metric_definitions()
    logistic, history = metrics['logistica'], metrics['historica']
    metrics['resumen_validacion'] = {
        'lectura': (f"De cada 100 alertas de la regresión, {100*logistic['precision']:.2f} aciertan; "
                    f"de cada 100 franjas con accidentes, detecta {100*logistic['recall']:.2f}."),
        'diferencia_pr_auc_logistica_menos_historica': logistic['pr_auc'] - history['pr_auc'],
        'diferencia_brier_logistica_menos_historica': logistic['brier'] - history['brier'],
        'comparacion': 'En PR-AUC una diferencia positiva favorece la regresión; en Brier, una negativa. Diferencias descriptivas, sin intervalos de confianza.',
        'alcance': 'Las métricas evalúan 2025. El diagnóstico de ajuste describe entrenamiento; no demuestra rendimiento futuro.',
    }
    return metrics
