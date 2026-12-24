#!/bin/sh
set -eu
SCRIPT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        exec "$candidate" "$SCRIPT_ROOT/scripts/install_codex.py" "$@"
    fi
done
printf '%s\n' 'Не найден Python 3.10 или новее. Установите Python с https://www.python.org/downloads/, откройте новый терминал и повторите установку.' >&2
exit 1
