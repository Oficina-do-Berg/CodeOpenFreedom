"""Small cross-platform helpers for interactive terminal key input."""

import os
import select
import sys
from contextlib import contextmanager


@contextmanager
def raw_terminal():
    """Put POSIX terminals in cbreak mode while preserving their old settings."""
    if os.name == "nt" or not sys.stdin.isatty():
        yield
        return

    import termios
    import tty

    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def key_available(timeout=0):
    if os.name == "nt":
        import msvcrt
        return msvcrt.kbhit()

    try:
        return bool(select.select([sys.stdin], [], [], timeout)[0])
    except (OSError, ValueError):
        return False


def read_key(blocking=False):
    """Read one key, normalizing Enter and arrow keys on Windows and POSIX."""
    if os.name == "nt":
        import msvcrt

        if not blocking and not msvcrt.kbhit():
            return b""
        key = msvcrt.getch()
        if key in (b"\x00", b"\xe0"):
            return key + msvcrt.getch()
        return key

    if not blocking and not key_available():
        return b""
    try:
        key = os.read(sys.stdin.fileno(), 1)
    except (OSError, ValueError):
        return b""

    if key in (b"\r", b"\n"):
        return b"\r"
    if key != b"\x1b" or not key_available(0.04):
        return key

    # POSIX terminals send ESC [ A/B for the arrow keys.
    if os.read(sys.stdin.fileno(), 1) != b"[" or not key_available(0.04):
        return b"\x1b"
    arrow = os.read(sys.stdin.fileno(), 1)
    return {b"A": b"\x00H", b"B": b"\x00P"}.get(arrow, b"\x1b")


def flush_keys():
    if os.name == "nt":
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getch()
        return

    while key_available():
        try:
            # At EOF select keeps reporting the descriptor as readable while
            # os.read returns b"" forever, so stop on the empty read.
            if not os.read(sys.stdin.fileno(), 1):
                break
        except (OSError, ValueError):
            break
