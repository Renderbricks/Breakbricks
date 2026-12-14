"""The copied editor modules, whether bbcore runs inside the add-on or on its own (pytest, child process)."""
try:
    from ..vendor import load       # breakbricks.bbcore
except ImportError:
    from vendor import load         # bbcore on the path, beside vendor

__all__ = ["load"]
