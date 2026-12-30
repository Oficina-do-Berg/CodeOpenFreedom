# -*- coding: utf-8 -*-
"""
Seleção de Idioma - CodeOpen (Windows + Linux/macOS)
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from utils.terminal import KeyReader, clear_screen, use_ansi

# Configurar UTF-8 no Windows
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')

USE_ANSI = use_ansi()

# Cores ANSI
if USE_ANSI:
    RED = '\033[91m'
    BOLD_RED = '\033[1;91m'
    DIM_WHITE = '\033[2;37m'
    RESET = '\033[0m'
else:
    RED = ''
    BOLD_RED = ''
    DIM_WHITE = ''
    RESET = ''

LOGO = """
    ██████╗ ██████╗ ██████╗ ███████╗ ██████╗ ██████╗ ███████╗███╗   ██╗
   ██╔════╝██╔═══██╗██╔══██╗██╔════╝██╔═══██╗██╔══██╗██╔════╝████╗  ██║
   ██║     ██║   ██║██║  ██║█████╗  ██║   ██║██████╔╝█████╗  ██╔██╗ ██║
   ██║     ██║   ██║██║  ██║██╔══╝  ██║   ██║██╔═══╝ ██╔══╝  ██║╚██╗██║
   ╚██████╗╚██████╔╝██████╔╝███████╗╚██████╔╝██║     ███████╗██║ ╚████║
    ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═══╝
                                            by OFICINA-DO-BERG
"""


def _warp_installed() -> bool:
    if shutil.which("warp-cli"):
        return True
    return Path(r"C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe").exists()


def _warp_note() -> str:
    if _warp_installed():
        return "Nota: O Cloudflare WARP deve estar ABERTO e LIGADO antes de iniciar."
    return "Nota: WARP nao encontrado - modo direto (fallback de modelos livres)."


def draw_menu(current, options):
    """Desenha o menu"""
    clear_screen()

    print(f"{RED}{LOGO}{RESET}")
    print()
    print(f"  {BOLD_RED}SELECT LANGUAGE / SELECIONE O IDIOMA{RESET}")
    print(f"  {DIM_WHITE}─────────────────────────────────────────{RESET}")
    print()

    for i, (label, _) in enumerate(options):
        if i == current:
            print(f"  {RED}>{RESET} {BOLD_RED}[ {label} ]{RESET}")
        else:
            print(f"    {DIM_WHITE}[ {label} ]{RESET}")

    print()
    print(f"  {DIM_WHITE}Use {RED}W/S{RESET} {DIM_WHITE}ou{RESET} {RED}↑/↓{RESET} {DIM_WHITE}|{RESET} {RED}ENTER{RESET} {DIM_WHITE}para selecionar{RESET}")
    print(f"  {DIM_WHITE}{_warp_note()}{RESET}")


def select_language():
    """Seletor de idioma"""
    options = [
        ("PORTUGUES", "pt"),
        ("ENGLISH", "en")
    ]
    current = 0
    last_current = -1
    script_dir = Path(__file__).resolve().parent

    with KeyReader() as keys:
        while True:
            # Redesenha apenas quando muda
            if current != last_current:
                draw_menu(current, options)
                last_current = current

            key = keys.get_key(timeout=0.05)
            if key is None:
                continue

            if key in ('up', 'w', 'W'):
                current = (current - 1) % len(options)
            elif key in ('down', 's', 'S'):
                current = (current + 1) % len(options)
            elif key == 'enter':
                _, lang_code = options[current]

                # Salvar idioma ao lado do script
                try:
                    (script_dir / '.language').write_text(lang_code, encoding='utf-8')
                except OSError:
                    pass

                clear_screen()
                print(f"{RED}{LOGO}{RESET}")
                print()
                print(f"  ✓ Language set to: {RED}{lang_code.upper()}{RESET}")
                print()
                time.sleep(0.5)

                # Iniciar CLI com o mesmo interpretador Python ativo
                # (mantém o diretório atual: o OpenCode abre na pasta de onde você chamou)
                clear_screen()
                subprocess.call([sys.executable, str(script_dir / 'cli.py'), lang_code])
                break
            elif key == 'esc':
                clear_screen()
                print("\n  Encerrando...")
                break


if __name__ == "__main__":
    try:
        select_language()
    except KeyboardInterrupt:
        clear_screen()
        print("\n  Encerrando...")
        sys.exit(0)
