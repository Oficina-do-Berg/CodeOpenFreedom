# -*- coding: utf-8 -*-
"""
Camada de terminal multiplataforma (Windows + Linux/macOS).

Concentra o que antes era exclusivo do msvcrt:
- limpar a tela;
- detectar suporte a ANSI;
- ler teclas (setas, Enter, ESC, W/S) em modo não-canônico no POSIX
  (termios + select), sem eco.
"""

import os
import select
import sys
import time
from typing import Optional

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    import msvcrt
else:
    import termios
    import tty


def use_ansi() -> bool:
    """True quando o terminal entende sequências ANSI."""
    if IS_WINDOWS:
        return bool(
            os.environ.get("WT_SESSION")
            or os.environ.get("TERM_PROGRAM") in ("vscode", "Windows Terminal")
            or os.environ.get("ANSICON")
            or os.environ.get("ConEmuANSI") == "ON"
        )
    term = os.environ.get("TERM", "")
    if not term:
        return False
    return term.lower() not in ("dumb", "unknown")


def clear_screen() -> None:
    """Limpa a tela do terminal."""
    if use_ansi():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()
    elif IS_WINDOWS:
        os.system("cls")
    else:
        os.system("clear")


_ARROWS = {
    "A": "up",
    "B": "down",
    "C": "right",
    "D": "left",
}


def _normalize_char(ch: str) -> Optional[str]:
    if ch in ("\r", "\n"):
        return "enter"
    if ch == "\x1b":
        return "esc"
    if ch in ("\x08", "\x7f"):
        return "backspace"
    if ch == " ":
        return "space"
    if ch == "\x03":
        raise KeyboardInterrupt
    return ch


class KeyReader:
    """Leitor de teclas com a mesma API no Windows e no Linux/macOS.

    No POSIX coloca o terminal em modo cbreak (sem eco, sem buffer de linha)
    enquanto o contexto estiver aberto e restaura o estado original ao sair.

    Uso:
        with KeyReader() as keys:
            key = keys.get_key(timeout=0.05)
    """

    def __init__(self, stream=None):
        self.stream = stream if stream is not None else sys.stdin
        self._fd: Optional[int] = None
        self._saved = None

    # ---------------------------------------------------------- modo tecla
    def __enter__(self) -> "KeyReader":
        if not IS_WINDOWS:
            try:
                fd = self.stream.fileno()
                if os.isatty(fd):
                    self._fd = fd
                    self._saved = termios.tcgetattr(fd)
                    tty.setcbreak(fd)
            except (AttributeError, OSError, ValueError, termios.error):
                self._fd = None
                self._saved = None
        return self

    def __exit__(self, *exc) -> None:
        if self._saved is not None and self._fd is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
            except (OSError, termios.error):
                pass
        self._saved = None

    # ------------------------------------------------------------- POSIX
    def _read_byte(self, timeout: Optional[float]) -> Optional[bytes]:
        """Lê 1 byte. Retorna None no timeout e b'' em EOF."""
        fd = None
        try:
            fd = self.stream.fileno()
        except (AttributeError, ValueError, OSError):
            fd = None

        if fd is not None:
            try:
                ready, _, _ = select.select([fd], [], [], timeout)
            except (OSError, ValueError):
                return None
            if not ready:
                return None
            try:
                return os.read(fd, 1)
            except OSError:
                return b""

        # stream sem fileno (raros casos de teste): leitura bloqueante
        data = self.stream.read(1)
        if not data:
            return b""
        return data.encode("utf-8", errors="replace")

    def _get_key_posix(self, timeout: Optional[float]) -> Optional[str]:
        first = self._read_byte(timeout)
        if not first:
            return None

        byte = first[0]

        if byte == 0x1B:
            # ESC pode ser a tecla ESC ou o começo de uma seta (ESC [ A / ESC O A)
            second = self._read_byte(0.03)
            if second in (b"[", b"O"):
                third = self._read_byte(0.03)
                if third is not None and third[:1].decode("ascii", "ignore") in _ARROWS:
                    return _ARROWS[third[:1].decode("ascii")]
                # consome o resto de sequências desconhecidas (ex.: ESC [ 5 ~)
                if third:
                    try:
                        code = third[0]
                    except IndexError:
                        return None
                    if not (0x40 <= code <= 0x7E):
                        while True:
                            nxt = self._read_byte(0.01)
                            if not nxt:
                                break
                            if 0x40 <= nxt[0] <= 0x7E:
                                break
                return None
            return "esc"

        if byte < 0x80:
            return _normalize_char(chr(byte))
        return None  # caractere multibyte não é usado nos menus

    # ----------------------------------------------------------- Windows
    def _get_key_windows(self, timeout: Optional[float]) -> Optional[str]:
        deadline = None if timeout is None else time.time() + timeout
        while not msvcrt.kbhit():
            if deadline is not None and time.time() >= deadline:
                return None
            time.sleep(0.01)

        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            second = msvcrt.getwch()
            mapping = {"H": "up", "P": "down", "K": "left", "M": "right"}
            return mapping.get(second)
        return _normalize_char(key)

    # -------------------------------------------------------------- API
    def get_key(self, timeout: Optional[float] = None) -> Optional[str]:
        """Próxima tecla normalizada, ou None no timeout.

        Retorna: 'up', 'down', 'left', 'right', 'enter', 'esc', 'backspace',
        'space' ou o caractere digitado (str). Ctrl+C levanta KeyboardInterrupt.
        """
        if IS_WINDOWS:
            return self._get_key_windows(timeout)
        return self._get_key_posix(timeout)


def wait_key() -> Optional[str]:
    """Espera qualquer tecla (bloqueante) e devolve a tecla normalizada."""
    with KeyReader() as keys:
        return keys.get_key(timeout=None)


def ask_confirm() -> bool:
    """Confirmação S/N ou Y/N em modo de tecla única (bloqueante)."""
    while True:
        key = wait_key()
        if key is None:
            return False
        low = key.lower()
        if low in ("s", "y"):
            return True
        if low in ("n", "esc", "enter"):
            return False
