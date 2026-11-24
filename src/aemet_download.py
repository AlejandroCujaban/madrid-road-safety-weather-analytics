"""Descarga los valores climatológicos diarios de AEMET OpenData para Madrid.

Guarda la respuesta original de cada estación y semestre en data/aemet/ sin
modificarla. La clave se lee de la variable de entorno AEMET_API_KEY o del
archivo .env de la raíz (excluido de Git); nunca se imprime.
Fuente: © AEMET (https://opendata.aemet.es).
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://opendata.aemet.es/opendata/api/valores/climatologicos/diarios/datos"
STATIONS = {"3195": "Madrid, Retiro", "3129": "Madrid Aeropuerto", "3196": "Madrid, Cuatro Vientos",
            "3194U": "Madrid, Ciudad Universitaria"}
FIRST, LAST = date(2019, 1, 1), date(2026, 8, 31)


def api_key() -> str:
    key = os.environ.get("AEMET_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("AEMET_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        raise SystemExit("Falta AEMET_API_KEY (variable de entorno o .env).")
    return key


def half_years(first: date, last: date):
    start = first
    while start <= last:
        end = date(start.year, 6, 30) if start.month <= 6 else date(start.year, 12, 31)
        yield start, min(end, last)
        start = end + timedelta(days=1)


def get(url: str, key: str | None = None, retries: int = 6) -> bytes:
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"api_key": key} if key else {})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if code == 404:
                raise
            wait = 20 * (attempt + 1) if code == 429 else 5 * (attempt + 1)
            print(f"   reintento en {wait}s ({code or e})", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"Sin respuesta tras {retries} intentos")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "aemet")
    args = parser.parse_args()
    key = api_key()
    args.out.mkdir(parents=True, exist_ok=True)
    for station in STATIONS:
        for a, b in half_years(FIRST, LAST):
            path = args.out / f"{station}_{a}_{b}.json"
            if path.exists():
                continue
            url = f"{BASE}/fechaini/{a}T00:00:00UTC/fechafin/{b}T23:59:59UTC/estacion/{station}"
            meta = json.loads(get(url, key))
            if meta.get("estado") != 200:
                print(f"{station} {a}–{b}: {meta.get('estado')} {meta.get('descripcion')}", flush=True)
                continue
            path.write_bytes(get(meta["datos"]))
            print(f"{station} {a}–{b}: guardado", flush=True)
            time.sleep(2)  # AEMET limits requests per minute
        meta_path = args.out / "metadatos.json"
        if not meta_path.exists():
            meta_path.write_bytes(get(meta["metadatos"]))


if __name__ == "__main__":
    main()
