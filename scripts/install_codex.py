"""Stdlib bootstrap for a clone; the same installer is included in the PyPI package."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sfu_converter.codex_install import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
