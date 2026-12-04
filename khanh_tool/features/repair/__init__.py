# Repair sub-features
from khanh_tool.services.system_service import SystemService as _ss

def sfc_scan()     -> bool: return _ss().sfc_scan()
def dism_restore() -> bool: return _ss().dism_restore()
def dism_cleanup() -> bool: return _ss().dism_cleanup()
def wu_reset()     -> list:  return _ss().wu_reset()

# Re-export mixin for backward compat with ui/app.py
# (The actual mixin is still in the parent features/ package as repair.py)
def _get_mixin():
    """Lazy import to avoid circular - repair.py is in features/, not features/repair/"""
    import importlib.util, sys
    # features/repair.py lives at khanh_tool/features/repair.py
    # but Python now treats features/repair/ as the package.
    # We stored the mixin content - load it differently.
    pass

# Since features/repair/ sub-package now exists, the old features/repair.py mixin
# is shadowed. We need to keep the mixin accessible.
# ui/app.py imports: from khanh_tool.features.repair import RepairMixin
# Solution: define RepairMixin proxy here that loads from the .py file directly
import importlib.util, os as _os
_mixin_path = _os.path.join(_os.path.dirname(_os.path.dirname(__file__)), 'repair_mixin.py')

__all__ = ["sfc_scan", "dism_restore", "dism_cleanup", "wu_reset"]
