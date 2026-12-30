#!/usr/bin/env bash
# CodeOpenFreedom - launcher para Linux
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -x "$SCRIPT_DIR/venv/bin/python" ]; then
    PYTHON="$SCRIPT_DIR/venv/bin/python"
else
    PYTHON="${PYTHON:-python3}"
fi

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python 3 nao encontrado. Instale o python3 e rode ./INSTALAR.sh"
    exit 1
fi

if ! "$PYTHON" -c "import psutil, requests" >/dev/null 2>&1; then
    echo "Dependencias ausentes. Rode ./INSTALAR.sh primeiro."
    exit 1
fi

# Mantem o diretorio atual: o OpenCode abre na pasta de onde voce chamou.
exec "$PYTHON" "$SCRIPT_DIR/select_language.py"
