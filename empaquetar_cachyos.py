# -*- coding: utf-8 -*-
"""Empaqueta CodeOpenFreedom en un solo archivo .run para Linux (CachyOS).

El resultado es un script de shell con icono de ejecución (`chmod +x`) que lleva
pegado al final un `tar.gz` codificado en base64. Al ejecutarlo en Linux:

1. descomprime la aplicación en ``~/.local/share/CodeOpenFreedom-CachyOS``,
2. conserva el idioma elegido en ejecuciones anteriores,
3. crea el ``venv`` e instala ``requirements.txt`` si hace falta,
4. deja un acceso directo en el Escritorio (si el entorno lo permite) y
5. abre el lanzador habitual.

El empaquetado se puede hacer desde cualquier sistema, Windows incluido, porque
el archivo se escribe con saltos de línea LF y rutas POSIX.

Uso::

    python empaquetar_cachyos.py            # genera CodeOpenFreedom-CachyOS.run
    python empaquetar_cachyos.py --salida /tmp/CodeOpen.run
"""

import argparse
import base64
import io
import sys
import tarfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_NAME = "CodeOpenFreedom-CachyOS.run"
PAYLOAD_MARK = "__PAYLOAD_BELOW__"

# Archivos sueltos de la raíz que forman parte del paquete.
INCLUDE_FILES = (
    "INICIAR.sh",
    "INSTALAR.sh",
    "LICENSE",
    "README.md",
    "README.es.md",
    "README.pt-BR.md",
    "README-CACHYOS.md",
    "GUIA-COMPLETO.md",
    "QUICKSTART.md",
    "DIAGNOSTICO-DESBLOQUEIO.md",
    "cli.py",
    "main.py",
    "requirements.txt",
    "select_language.py",
)

# Carpetas que se copian completas.
INCLUDE_DIRS = ("assets", "core", "utils")

# Nunca viajan al paquete: cachés, entornos y material de desarrollo.
EXCLUDE_DIRS = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    "venv",
    "tests",
    "demos",
    "zcode-quota-panel",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp", ".bak", ".old", ".swp", ".swo"}
# Archivos cuyo contenido se normaliza a LF antes de empaquetar.
TEXT_SUFFIXES = {".sh", ".py", ".md", ".txt", ".json", ".toml", ".ini", ".cfg"}

# Script que se ejecuta al abrir el .run. Es la cabecera del archivo final.
LAUNCHER = r"""#!/usr/bin/env bash
# CodeOpenFreedom para Linux (CachyOS): instalador de un solo archivo.
# Generado por empaquetar_cachyos.py; no editar a mano.
set -euo pipefail

APP_NAME="CodeOpenFreedom-CachyOS"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/$APP_NAME"
PAYLOAD_MARK="__PAYLOAD_BELOW__"

salir_con_error() {
    printf 'Error: %s\n' "$1" >&2
    read -r -p 'Pulsa Enter para cerrar...' _ || true
    exit 1
}

[[ -f "$0" ]] || salir_con_error 'ejecuta este archivo desde el disco (no por tubería).'
command -v python3 >/dev/null 2>&1 || salir_con_error 'falta Python 3. Instalalo con: sudo pacman -S python'
command -v tar >/dev/null 2>&1 || salir_con_error 'falta tar.'
command -v base64 >/dev/null 2>&1 || salir_con_error 'falta base64 (paquete coreutils).'

MARK_LINE="$(awk -v mark="$PAYLOAD_MARK" '$0 == mark { print NR; exit }' "$0")"
[[ -n "${MARK_LINE:-}" ]] || salir_con_error 'el archivo está incompleto: falta el bloque de datos.'

printf 'Instalando %s en %s\n' "$APP_NAME" "$DEST"
mkdir -p -- "$DEST"

# El idioma elegido vive en el destino: se restaura tras descomprimir.
SAVED_LANG=""
if [[ -f "$DEST/.language" ]]; then
    SAVED_LANG="$(cat "$DEST/.language")"
fi

if ! tail -n "+$((MARK_LINE + 1))" "$0" | base64 -d | tar -xzf - -C "$DEST"; then
    salir_con_error 'no se pudieron descomprimir los datos del paquete.'
fi

if [[ -n "$SAVED_LANG" ]]; then
    printf '%s\n' "$SAVED_LANG" > "$DEST/.language"
fi
chmod +x "$DEST/INICIAR.sh" "$DEST/INSTALAR.sh" 2>/dev/null || true

PYTHON="$DEST/venv/bin/python"
if [[ ! -x "$PYTHON" ]] || ! "$PYTHON" -c 'import psutil, requests' >/dev/null 2>&1; then
    printf 'Preparando el entorno de Python (solo la primera vez)...\n'
    python3 -m venv "$DEST/venv" 2>/dev/null \
        || salir_con_error 'no se pudo crear el entorno virtual. Instalá venv con: sudo pacman -S python'
    "$PYTHON" -m pip install --upgrade pip >/dev/null 2>&1 || true
    "$PYTHON" -m pip install -r "$DEST/requirements.txt" \
        || salir_con_error 'no se pudieron instalar las dependencias (revisá tu conexión).'
fi

# Acceso directo en el Escritorio, sin interrumpir si el entorno no lo permite.
crear_acceso_directo() {
    local escritorio=""
    if command -v xdg-user-dir >/dev/null 2>&1; then
        escritorio="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
    fi
    if [[ -z "$escritorio" || ! -d "$escritorio" ]]; then
        for candidato in "$HOME/Desktop" "$HOME/Escritorio"; do
            [[ -d "$candidato" ]] && { escritorio="$candidato"; break; }
        done
    fi
    [[ -n "$escritorio" && -d "$escritorio" ]] || return 0

    local archivo="$escritorio/$APP_NAME.desktop"
    cat > "$archivo" <<EOF
[Desktop Entry]
Type=Application
Name=CodeOpenFreedom
Comment=Lanzador de CodeOpenFreedom (WARP + OpenCode)
Exec="$DEST/INICIAR.sh"
Icon=utilities-terminal
Terminal=true
Categories=Development;
EOF
    chmod +x "$archivo" 2>/dev/null || true
    command -v gio >/dev/null 2>&1 \
        && gio set "$archivo" metadata::trusted true >/dev/null 2>&1 || true
}

crear_acceso_directo || true

if [[ ! -t 0 || ! -t 1 ]]; then
    printf 'Listo. Abrí el lanzador desde una terminal: %s/INICIAR.sh\n' "$DEST"
    exit 0
fi

exec bash "$DEST/INICIAR.sh"
"""


def iter_payload_files():
    """Devuelve (ruta en disco, nombre dentro del tar) de cada archivo."""
    for name in INCLUDE_FILES:
        path = BASE_DIR / name
        if path.is_file():
            yield path, name
        else:
            print("aviso: falta %s, se omite" % name, file=sys.stderr)

    for folder in INCLUDE_DIRS:
        root = BASE_DIR / folder
        if not root.is_dir():
            print("aviso: falta la carpeta %s, se omite" % folder, file=sys.stderr)
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(BASE_DIR)
            if any(part in EXCLUDE_DIRS for part in relative.parts):
                continue
            if path.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            yield path, relative.as_posix()


def payload_bytes(path: Path, arcname: str) -> bytes:
    """Contenido a empaquetar, con CRLF normalizado en los archivos de texto.

    Un checkout de Windows puede dejar los ``.sh`` con CRLF y entonces el
    lanzador instalado falla con ``bad interpreter``. El payload siempre viaja
    en LF, sin importar cómo esté el árbol de trabajo.
    """
    data = path.read_bytes()
    if Path(arcname).suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n")
    return data


def build_archive() -> tuple:
    """Crea el tar.gz en memoria y devuelve (bytes, cantidad de archivos)."""
    buffer = io.BytesIO()
    files = sorted(iter_payload_files(), key=lambda item: item[1])

    with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=9) as tar:
        for path, arcname in files:
            data = payload_bytes(path, arcname)
            info = tar.gettarinfo(str(path), arcname=arcname)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o755 if path.suffix == ".sh" else 0o644
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    return buffer.getvalue(), len(files)


def write_run_file(raw_archive: bytes, output: Path) -> None:
    payload = base64.encodebytes(raw_archive).decode("ascii")
    contenido = LAUNCHER + "\n" + PAYLOAD_MARK + "\n" + payload
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(contenido)
    try:
        output.chmod(0o755)
    except OSError:
        pass


def verify_run_file(output: Path) -> list:
    """Relee el .run, extrae el payload y devuelve los nombres del tar."""
    # Se miran los bytes: leer como texto traduciría CRLF a LF y taparía el error.
    if b"\r" in output.read_bytes():
        raise SystemExit("error: el .run quedó con saltos de línea CRLF.")

    texto = output.read_text(encoding="utf-8")
    if PAYLOAD_MARK not in texto:
        raise SystemExit("error: el .run no tiene el marcador del payload.")

    cabecera, payload = texto.split("\n" + PAYLOAD_MARK + "\n", 1)
    if "set -euo pipefail" not in cabecera:
        raise SystemExit("error: la cabecera del .run no es el lanzador esperado.")

    raw = base64.b64decode(payload)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        return sorted(tar.getnames())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Genera el archivo único CodeOpenFreedom-CachyOS.run para Linux."
    )
    parser.add_argument(
        "--salida",
        type=Path,
        default=BASE_DIR / OUTPUT_NAME,
        help="ruta del archivo generado (por defecto: %(default)s)",
    )
    args = parser.parse_args(argv)

    raw, cantidad = build_archive()
    write_run_file(raw, args.salida)
    nombres = verify_run_file(args.salida)

    print("Archivo generado: %s" % args.salida)
    print("Archivos empaquetados: %d (%.1f KB comprimidos)" % (cantidad, len(raw) / 1024))
    print("Contenido verificado: %d entradas en el tar" % len(nombres))
    if len(nombres) != cantidad:
        print("aviso: el tar tiene %d entradas y se esperaban %d" % (len(nombres), cantidad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
