"""Data-driven use cases for the JEV / Laya decision layer.

Importing this package registers every use case module that exists, so the API sees them all
at server start. A module that is not there yet is skipped; a module that is there but broken
raises.
"""

import importlib

for _name in ("institution", "marketing", "healthcare"):
    try:
        importlib.import_module(f"{__name__}.{_name}")
    except ModuleNotFoundError as _exc:
        if _exc.name != f"{__name__}.{_name}":
            raise
