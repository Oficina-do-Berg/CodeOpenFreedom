#!/usr/bin/env bash
# Lanzador de CodeOpenFreedom para Linux (CachyOS).

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 1
cd -- "$SCRIPT_DIR" || exit 1

if [[ ! -t 0 || ! -t 1 ]]; then
    printf 'Abre este lanzador desde una terminal para usar el menú interactivo.\n'
    exit 1
fi

if [[ -x "$SCRIPT_DIR/venv/bin/python" ]]; then
    PYTHON="$SCRIPT_DIR/venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
    PYTHON="$(command -v python)"
else
    printf 'Error: no se encontró Python. Instálalo con: sudo pacman -S python\n'
    read -r -p 'Pulsa Enter para cerrar...'
    exit 1
fi

if ! "$PYTHON" -c 'import psutil, requests' >/dev/null 2>&1; then
    printf 'Faltan dependencias de Python. Ejecuta primero: bash INSTALAR.sh\n'
    read -r -p 'Pulsa Enter para cerrar...'
    exit 1
fi

"$PYTHON" select_language.py
STATUS=$?
read -r -p 'Pulsa Enter para cerrar...'
exit "$STATUS"
