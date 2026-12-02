#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python="${N110_PYTHON:-.venv/bin/python}"
"$python" -m PyInstaller --clean --noconfirm --onedir --windowed \
  --name Nokia110Explorer --add-data 'resources:resources' main.py
