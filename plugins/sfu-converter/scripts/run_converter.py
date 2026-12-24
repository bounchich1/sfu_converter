"""Run the installer-bound converter while retaining the user's project working directory."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    config = Path(__file__).resolve().parents[1] / "runtime.json"
    try:
        runtime = json.loads(config.read_text(encoding="utf-8"))
        python, template = Path(runtime["python"]), Path(runtime["template"])
        module_root = Path(runtime["module_root"])
        if not python.is_file() or not template.is_file() or not (module_root / "sfu_converter/cli.py").is_file():
            raise OSError()
    except (OSError, ValueError, KeyError):
        print(
            "Окружение SFU Converter не найдено или повреждено. Запустите install.ps1 "
            "(macOS/Linux: sh install.sh) из клона репозитория и перезапустите Codex.",
            file=sys.stderr,
        )
        return 1
    if "convert" in args and not any(arg == "--template" or arg.startswith("--template=") for arg in args):
        args += ["--template", str(template), "--skip-generated-front-matter"]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    # Do not let an unrelated project override the converter installed in this runtime.
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    try:
        code = (
            "import sys; sys.path.insert(0, sys.argv.pop(1)); "
            "from sfu_converter.cli import main; raise SystemExit(main())"
        )
        return subprocess.run(
            [str(python), "-I", "-X", "utf8", "-c", code, str(module_root), *args],
            env=environment,
            check=False,
        ).returncode
    except OSError:
        print("Не удалось запустить Python конвертера. Повторите установку плагина.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
