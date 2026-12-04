"""Festivos aproximados de Madrid capital para los modelos de recuento."""
from datetime import date, timedelta

# Festivos nacionales fijos, 2 de mayo (Comunidad), 15 de mayo y 9 de noviembre
# (ciudad), más Jueves y Viernes Santo. No se modelan traslados a lunes ni los
# cambios autonómicos de cada año.
FIXED_HOLIDAYS = [(1, 1), (1, 6), (5, 1), (5, 2), (5, 15), (8, 15), (10, 12), (11, 1),
                  (11, 9), (12, 6), (12, 8), (12, 25)]


# ==============================================================================
# PASO 1: Calcular el Domingo de Resurrección de un año
# QUÉ: Aplicar el algoritmo gregoriano anónimo (Meeus/Jones/Butcher).
# POR QUÉ: Jueves y Viernes Santo cambian cada año y concentran desplazamientos;
# sin ellos el modelo confunde la Semana Santa con días laborables normales.
# ==============================================================================
def easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


# ==============================================================================
# PASO 2: Listar los festivos de un rango de años
# QUÉ: Unir los festivos fijos con Jueves y Viernes Santo de cada año.
# POR QUÉ: Una sola lista ordenada sirve igual para el panel diario y el horario.
# ==============================================================================
def holidays(years):
    days = []
    for year in years:
        days += [date(year, month, day) for month, day in FIXED_HOLIDAYS]
        sunday = easter(year)
        days += [sunday - timedelta(days=3), sunday - timedelta(days=2)]
    return sorted(days)
