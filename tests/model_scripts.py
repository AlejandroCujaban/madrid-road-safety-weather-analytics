"""Carga los scripts numerados para verificar su implementación real."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def load_script(name):
    path = Path(__file__).resolve().parents[1] / "src" / f"{name}.py"
    spec = spec_from_file_location(name.replace(".", "_"), path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
