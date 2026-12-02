#!/bin/bash
set -eu
export PYTHONIOENCODING=utf-8
cd -- "$(dirname -- "$0")"
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'from PySide6.QtWidgets import QApplication' >/dev/null 2>&1; then
    .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python main.py
