"""Rutas compartidas de las dos fuentes y de la demostración."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / 'data/processed'
AYUNTAMIENTO = PROCESSED / 'train/ayuntamiento'
AEMET = PROCESSED / 'train/aemet'
STREAMING = PROCESSED / 'streaming/ayuntamiento'
AEMET_DAILY = AEMET / '02-aemet_diario'


# ==============================================================================
# PASO 1: Localizar la entrada diaria que el equipo ya reorganizó
# QUÉ: Admitir también el directorio existente con un espacio inicial.
# POR QUÉ: La lectura debe funcionar sin mover los resultados locales del equipo.
# ==============================================================================
def aemet_daily_input():
    existing = AEMET / ' 02-aemet_diario'
    return existing if existing.exists() and not AEMET_DAILY.exists() else AEMET_DAILY
