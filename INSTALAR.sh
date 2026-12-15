#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd -- "$SCRIPT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
    printf 'Falta Python 3. Instálalo en CachyOS con: sudo pacman -S python\n'
    exit 1
fi

printf 'Creando entorno virtual...\n'
python3 -m venv venv
printf 'Instalando dependencias de CodeOpenFreedom...\n'
venv/bin/python -m pip install -r requirements.txt

printf '\nDependencias de Python listas.\n'
if ! command -v warp-cli >/dev/null 2>&1; then
    printf 'Aviso: no se encontró warp-cli; instala y configura Cloudflare WARP para usar la conexión WARP.\n'
fi
if ! command -v opencode >/dev/null 2>&1; then
    printf 'Aviso: no se encontró opencode; instala OpenCode y asegúrate de que esté en PATH.\n'
fi
printf '\nInicia el programa con: ./INICIAR.sh\n'
