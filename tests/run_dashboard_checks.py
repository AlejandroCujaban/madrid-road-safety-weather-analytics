"""Ejecuta las comprobaciones rápidas del dashboard sin modelos ni Spark activos."""
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULES = ['test_dashboard', 'test_dashboard_maps', 'test_dashboard_weather',
           'test_dashboard_prediction', 'test_dashboard_day_prediction',
           'test_dashboard_history', 'test_dashboard_prediction_flow', 'test_dashboard_assistant',
           'test_eda_datasets']


# ==============================================================================
# PASO 1: Localizar código y pruebas sin depender del directorio de trabajo
# QUÉ: Usar el mismo comando en terminal y en GitHub Actions.
# POR QUÉ: Evitar listas de pruebas distintas entre la comprobación local y CI.
# ==============================================================================
def main():
    for folder in ['', 'src/backend', 'src/frontend', 'tests']:
        sys.path.insert(0, str(ROOT / folder))
    suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        return 1
    node = shutil.which('node')
    if node is None:
        print('Falta Node.js para comprobar el reajuste de los gráficos.', file=sys.stderr)
        return 1
    script = ROOT / 'tests/test_dashboard_resize.cjs'
    return subprocess.run([node, str(script)], cwd=ROOT, check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
