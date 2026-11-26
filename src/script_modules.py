"""Carga los scripts numerados cuyo nombre contiene el separador de subfase."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


# ==============================================================================
# PASO 1: Cargar un script de fase por su archivo
# QUÉ: Resolver el módulo en src y ejecutar sus definiciones.
# POR QUÉ: Python interpreta el punto de 02.1 como un paquete al usar import_module.
# ==============================================================================
def load_script(name):
    path = Path(__file__).resolve().parent / f'{name}.py'
    spec = spec_from_file_location(name.replace('.', '_'), path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
