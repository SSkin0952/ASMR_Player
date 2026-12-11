"""Prefer an activated virtual environment; retain the existing portable setup."""
from pathlib import Path
import struct
import sys


def configure_runtime(root):
    runtime=Path(root)/'_runtime'
    if sys.prefix==sys.base_prefix and sys.version_info[:2]==(3,10) and struct.calcsize('P')==8 and runtime.is_dir():
        sys.path.insert(0,str(runtime))
