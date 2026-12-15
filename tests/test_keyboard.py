# -*- coding: utf-8 -*-
"""Checks for ``utils.keyboard``: the two platform branches, with fakes.

Windows is exercised through a fake ``msvcrt`` module and POSIX through a fake
``stdin`` plus a patched ``os.name``, so the suite runs the same anywhere and
never waits for a real key.
"""

import contextlib
import sys

import pytest

import utils.keyboard as keyboard


class FakeStdin:
    """Stdin de mentira: entrega los bytes de a uno y dice si queda algo."""

    def __init__(self, data=b""):
        self.data = bytearray(data)

    def fileno(self):
        return 0

    def isatty(self):
        return False

    def read(self, fd, n):
        if not self.data:
            return b""
        byte = bytes(self.data[:1])
        del self.data[:1]
        return byte

    def available(self, timeout=0):
        return bool(self.data)


class FakeMsvcrt:
    def __init__(self, keys=b""):
        self.keys = bytearray(keys)
        self.consumed = 0

    def kbhit(self):
        return bool(self.keys)

    def getch(self):
        if not self.keys:
            return b""
        byte = bytes(self.keys[:1])
        del self.keys[:1]
        self.consumed += 1
        return byte


@pytest.fixture
def posix(monkeypatch):
    """Deja el módulo en la rama POSIX con un stdin controlado.

    Se parchean los tres puntos de contacto reales (``os.read``, ``os.name`` y
    ``select.select``) para que ninguna prueba espere una tecla de verdad.
    """
    monkeypatch.setattr(keyboard.os, "name", "posix")
    stdin = FakeStdin()
    monkeypatch.setattr(keyboard.sys, "stdin", stdin)
    monkeypatch.setattr(keyboard.os, "read", stdin.read)
    monkeypatch.setattr(
        keyboard.select,
        "select",
        lambda reads, writes, errors, timeout: ([stdin], [], []) if stdin.available() else ([], [], []),
    )
    return stdin


@pytest.fixture
def windows(monkeypatch):
    """Deja el módulo en la rama Windows con un msvcrt falso."""
    monkeypatch.setattr(keyboard.os, "name", "nt")
    falso = FakeMsvcrt()
    monkeypatch.setitem(sys.modules, "msvcrt", falso)
    return falso


# --- raw_terminal ---------------------------------------------------------


def test_raw_terminal_on_windows_only_yields(windows):
    with keyboard.raw_terminal() as valor:
        assert valor is None


def test_raw_terminal_without_a_tty_only_yields(posix):
    with keyboard.raw_terminal() as valor:
        assert valor is None


def test_raw_terminal_on_posix_restores_the_settings(monkeypatch, posix):
    llamadas = []

    class FakeTermios:
        TCSADRAIN = 1

        @staticmethod
        def tcgetattr(fd):
            llamadas.append(("get", fd))
            return ["previo"]

        @staticmethod
        def tcsetattr(fd, when, prev):
            llamadas.append(("set", fd, prev))

    class FakeTty:
        @staticmethod
        def setcbreak(fd):
            llamadas.append(("cbreak", fd))

    monkeypatch.setattr(posix, "isatty", lambda: True)
    monkeypatch.setitem(sys.modules, "termios", FakeTermios)
    monkeypatch.setitem(sys.modules, "tty", FakeTty)

    with keyboard.raw_terminal():
        pass

    assert llamadas == [("get", 0), ("cbreak", 0), ("set", 0, ["previo"])]


def test_raw_terminal_restores_even_when_the_block_fails(monkeypatch, posix):
    llamadas = []

    class FakeTermios:
        TCSADRAIN = 1

        @staticmethod
        def tcgetattr(fd):
            return ["previo"]

        @staticmethod
        def tcsetattr(fd, when, prev):
            llamadas.append(prev)

    class FakeTty:
        @staticmethod
        def setcbreak(fd):
            pass

    monkeypatch.setattr(posix, "isatty", lambda: True)
    monkeypatch.setitem(sys.modules, "termios", FakeTermios)
    monkeypatch.setitem(sys.modules, "tty", FakeTty)

    with pytest.raises(RuntimeError):
        with keyboard.raw_terminal():
            raise RuntimeError("boom")

    assert llamadas == [["previo"]]


# --- key_available --------------------------------------------------------


def test_key_available_on_windows_asks_msvcrt(windows):
    assert keyboard.key_available() is False

    windows.keys.extend(b"a")

    assert keyboard.key_available() is True


def test_key_available_on_posix_uses_select_taking_the_timeout(monkeypatch, posix):
    visto = []

    def fake_select(reads, writes, errors, timeout):
        visto.append(timeout)
        return ([posix], [], []) if posix.data else ([], [], [])

    monkeypatch.setattr(keyboard.select, "select", fake_select)
    posix.data.extend(b"x")

    assert keyboard.key_available(0.5) is True
    assert visto == [0.5]

    posix.data.clear()

    assert keyboard.key_available() is False


def test_key_available_is_false_when_select_fails(monkeypatch, posix):
    def fake_select(*args, **kwargs):
        raise ValueError("cerrado")

    monkeypatch.setattr(keyboard.select, "select", fake_select)

    assert keyboard.key_available() is False


# --- read_key -------------------------------------------------------------


def test_read_key_on_windows_without_a_key_returns_nothing(windows):
    assert keyboard.read_key() == b""


def test_read_key_on_windows_returns_the_byte(windows):
    windows.keys.extend(b"w")

    assert keyboard.read_key() == b"w"


def test_read_key_on_windows_glues_the_arrow_prefix(windows):
    windows.keys.extend(b"\xe0H")

    assert keyboard.read_key() == b"\xe0H"


def test_read_key_on_windows_can_block(windows):
    windows.keys.extend(b"a")

    assert keyboard.read_key(blocking=True) == b"a"


def test_read_key_on_posix_translates_line_feed_to_carriage_return(posix):
    posix.data.extend(b"\n")

    assert keyboard.read_key() == b"\r"


def test_read_key_on_posix_without_data_returns_nothing(posix):
    assert keyboard.read_key() == b""


def test_read_key_on_posix_maps_the_arrow_keys(posix):
    posix.data.extend(b"\x1b[A")

    assert keyboard.read_key() == b"\x00H"


def test_read_key_on_posix_maps_the_down_arrow(posix):
    posix.data.extend(b"\x1b[B")

    assert keyboard.read_key() == b"\x00P"


def test_a_lone_escape_is_the_escape_key(posix):
    posix.data.extend(b"\x1b")

    assert keyboard.read_key() == b"\x1b"


def test_escape_followed_by_something_else_is_still_escape(posix):
    posix.data.extend(b"\x1bz")

    assert keyboard.read_key() == b"\x1b"


def test_an_unknown_arrow_sequence_is_escape(posix):
    posix.data.extend(b"\x1b[C")

    assert keyboard.read_key() == b"\x1b"


def test_read_key_survives_a_closed_stdin(monkeypatch, posix):
    def fake_read(fd, n):
        raise OSError("cerrado")

    monkeypatch.setattr(keyboard.os, "read", fake_read)
    posix.data.extend(b"a")

    assert keyboard.read_key() == b""


# --- flush_keys -----------------------------------------------------------


def test_flush_keys_on_windows_drains_msvcrt(windows):
    windows.keys.extend(b"abc")

    keyboard.flush_keys()

    assert windows.kbhit() is False


def test_flush_keys_on_posix_drains_stdin(monkeypatch, posix):
    posix.data.extend(b"abc")
    monkeypatch.setattr(keyboard, "key_available", posix.available)

    keyboard.flush_keys()

    assert posix.available() is False


def test_flush_keys_stops_when_reading_fails(monkeypatch, posix):
    posix.data.extend(b"abc")
    monkeypatch.setattr(keyboard, "key_available", lambda timeout=0: True)

    def fake_read(fd, n):
        raise ValueError("sin fileno")

    monkeypatch.setattr(keyboard.os, "read", fake_read)

    keyboard.flush_keys()


def test_flush_keys_stops_at_end_of_input(monkeypatch, posix):
    """En EOF select sigue diciendo "hay datos", pero os.read devuelve b"".

    Sin un corte explícito el bucle de drenado giraría para siempre, así que la
    prueba falla con un error en vez de colgarse si vuelve el bucle infinito.
    """
    lecturas = []
    monkeypatch.setattr(keyboard, "key_available", lambda timeout=0: True)

    def fake_read(fd, n):
        lecturas.append(n)
        if len(lecturas) > 5:
            raise AssertionError("flush_keys no corta en EOF")
        return b""

    monkeypatch.setattr(keyboard.os, "read", fake_read)

    keyboard.flush_keys()

    assert lecturas == [1]
