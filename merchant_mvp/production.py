"""Production entry point refuses implicit demo settings, even if the environment was omitted."""
from . import runtime

runtime.validate_runtime()

from .api import app

__all__ = ["app"]
