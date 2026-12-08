"""Historical validation adapter, including unmodified legacy producers.

Only this benchmark process adapts an old producer that predates explicit
contexts. Its original structural/inventory checks still run, after the new
validator independently proves the exact input bytes and original date.
"""
import importlib.util
import inspect
import json
import subprocess
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('_benchmark_frozen_validation',ROOT/'scripts'/'frozen_validation.py')
validation=importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)


def verified_sources(source,lock_path):
    lock=validation.load_lock(lock_path,'source-pair')
    subprocess.run([sys.executable,str(ROOT/'scripts'/'public_sources.py'),'check',str(source),
                    '--frozen-lock',str(lock_path)],check=True,stdout=subprocess.DEVNULL)
    return lock


@contextmanager
def catalog_context(module,lock):
    validation.validate_lock(lock,'source-pair')
    if 'frozen' in inspect.signature(module.manifest).parameters:
        yield {'frozen':lock}
        return
    original=module.manifest
    def historical_manifest(root,today=None):
        value=json.loads((Path(root)/'manifest.json').read_text(encoding='utf-8'))
        validation.validate_manifest(lock,value)
        # Exact snapshot/date were proved above; retain every old validation
        # rule and supply only the declared historical reference date.
        return original(root,date.fromisoformat(lock['created']))
    module.manifest=historical_manifest
    try:yield {}
    finally:module.manifest=original
