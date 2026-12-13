# -*- coding: utf-8 -*-
"""Checks for ``select_language``: el idioma guardado, el menú y el arranque.

El selector real abre la terminal en modo crudo y lanza ``cli.py`` como
subproceso, así que las pruebas reemplazan teclado, reloj y ``subprocess.call``,
y guardan ``.language`` en ``tmp_path`` para no tocar el del repo.
"""

import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

import select_language
from utils import keyboard

OPTIONS = [("PORTUGUES", "pt"), ("ENGLISH", "en")]


@pytest.fixture
def lang_file(tmp_path, monkeypatch):
    path = tmp_path / ".language"
    monkeypatch.setattr(select_language, "LANGUAGE_FILE", str(path))
    return path


class Keys:
    """Cola de teclas: ``key_available`` avisa si queda algo por leer."""

    def __init__(self):
        self.queued = []
        self.flushes = 0

    def available(self, timeout=0):
        return bool(self.queued)

    def read(self, blocking=False):
        return self.queued.pop(0) if self.queued else b""

    def flush(self):
        self.flushes += 1


@pytest.fixture
def picker(monkeypatch, lang_file):
    keys = Keys()
    draws = []
    sleeps = []
    calls = []
    monkeypatch.setattr(select_language, "raw_terminal", nullcontext)
    monkeypatch.setattr(select_language, "key_available", keys.available)
    monkeypatch.setattr(select_language, "read_key", keys.read)
    monkeypatch.setattr(select_language, "flush_keys", keys.flush)
    monkeypatch.setattr(
        select_language,
        "draw_menu",
        lambda current, options: draws.append(current),
    )
    monkeypatch.setattr(select_language, "clear_screen", lambda: None)
    monkeypatch.setattr(select_language, "time", SimpleNamespace(sleep=sleeps.append))
    monkeypatch.setattr(
        select_language,
        "subprocess",
        SimpleNamespace(call=calls.append),
    )
    return SimpleNamespace(
        keys=keys,
        draws=draws,
        sleeps=sleeps,
        calls=calls,
        file=lang_file,
    )


# --- supports_ansi ---------------------------------------------------------


def test_windows_needs_windows_terminal_or_vscode(monkeypatch):
    monkeypatch.setattr(
        select_language,
        "os",
        SimpleNamespace(name="nt", environ={"WT_SESSION": "1"}),
    )
    assert select_language.supports_ansi() == "1"

    monkeypatch.setattr(
        select_language,
        "os",
        SimpleNamespace(name="nt", environ={"TERM_PROGRAM": "vscode"}),
    )
    assert select_language.supports_ansi() is True

    monkeypatch.setattr(
        select_language,
        "os",
        SimpleNamespace(name="nt", environ={}),
    )
    assert select_language.supports_ansi() is False


@pytest.mark.parametrize(
    ("isatty", "term", "esperado"),
    [(True, "xterm", True), (False, "xterm", False), (True, "dumb", False)],
)
def test_posix_needs_a_tty_that_is_not_dumb(monkeypatch, isatty, term, esperado):
    monkeypatch.setattr(
        select_language,
        "os",
        SimpleNamespace(name="posix", environ={"TERM": term}),
    )
    monkeypatch.setattr(
        select_language,
        "sys",
        SimpleNamespace(stdout=SimpleNamespace(isatty=lambda: isatty)),
    )

    assert select_language.supports_ansi() is esperado


# --- clear_screen ----------------------------------------------------------


def test_clear_screen_uses_ansi(monkeypatch, capsys):
    monkeypatch.setattr(select_language, "USE_ANSI", True)
    monkeypatch.setattr(select_language, "CLEAR", "\033[2J\033[H")

    select_language.clear_screen()

    assert capsys.readouterr().out == "\033[2J\033[H"


@pytest.mark.parametrize(("name", "esperado"), [("nt", "cls"), ("posix", "clear")])
def test_clear_screen_without_ansi_shells_out(monkeypatch, name, esperado):
    lanzados = []
    monkeypatch.setattr(select_language, "USE_ANSI", False)
    monkeypatch.setattr(
        select_language,
        "os",
        SimpleNamespace(name=name, system=lanzados.append),
    )

    select_language.clear_screen()

    assert lanzados == [esperado]


# --- draw_menu -------------------------------------------------------------


def test_draw_menu_marks_the_highlighted_option(monkeypatch, capsys):
    for name in ("RED", "BOLD_RED", "DIM_WHITE", "RESET"):
        monkeypatch.setattr(select_language, name, "")
    monkeypatch.setattr(select_language, "clear_screen", lambda: None)

    select_language.draw_menu(1, OPTIONS)

    salida = capsys.readouterr().out
    assert "SELECT LANGUAGE / SELECIONE O IDIOMA" in salida
    assert "    [ PORTUGUES ]" in salida
    assert "  > [ ENGLISH ]" in salida
    assert "Nota: Cloudflare WARP e warp-cli precisam estar instalados" in salida


# --- saved_language --------------------------------------------------------


def test_saved_language_without_a_file_is_none(lang_file):
    assert select_language.saved_language(OPTIONS) is None


@pytest.mark.parametrize(("texto", "indice"), [("en", 1), ("pt", 0), (" en \n", 1)])
def test_saved_language_maps_the_code_to_its_row(lang_file, texto, indice):
    lang_file.write_text(texto, encoding="utf-8")

    assert select_language.saved_language(OPTIONS) == indice


def test_an_unknown_saved_code_is_none(lang_file):
    lang_file.write_text("es", encoding="utf-8")

    assert select_language.saved_language(OPTIONS) is None


def test_an_unreadable_language_file_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(select_language, "LANGUAGE_FILE", str(tmp_path))

    assert select_language.saved_language(OPTIONS) is None


# --- select_language -------------------------------------------------------


def test_enter_accepts_the_first_option(picker, lang_file, capsys):
    picker.keys.queued.append(b"\r")

    select_language.select_language()

    assert picker.draws == [0]
    assert picker.keys.flushes == 1
    assert lang_file.read_text(encoding="utf-8") == "pt"
    assert picker.calls == [[sys.executable, select_language.CLI_SCRIPT, "pt"]]
    assert "Language set to: PT" in capsys.readouterr().out
    assert 0.5 in picker.sleeps


@pytest.mark.parametrize("tecla", [b"s", b"S", b"\x00P", b"\xe0P"])
def test_the_down_keys_move_to_english(picker, lang_file, tecla):
    picker.keys.queued.extend([tecla, b"\r"])

    select_language.select_language()

    assert picker.draws == [0, 1]
    assert lang_file.read_text(encoding="utf-8") == "en"
    assert picker.calls[0][-1] == "en"


@pytest.mark.parametrize("tecla", [b"w", b"W", b"\x00H", b"\xe0H"])
def test_the_up_keys_wrap_to_the_last_option(picker, lang_file, tecla):
    picker.keys.queued.extend([tecla, b"\r"])

    select_language.select_language()

    assert picker.draws == [0, 1]
    assert lang_file.read_text(encoding="utf-8") == "en"


def test_the_saved_language_is_preselected(picker, lang_file):
    lang_file.write_text("en", encoding="utf-8")
    picker.keys.queued.append(b"\r")

    select_language.select_language()

    assert picker.draws == [1]
    assert picker.calls[0][-1] == "en"


def test_unknown_keys_are_ignored(picker, lang_file):
    picker.keys.queued.extend([b"x", b"\t", b"\r"])

    select_language.select_language()

    assert picker.draws == [0]
    assert lang_file.read_text(encoding="utf-8") == "pt"
    assert picker.keys.flushes == 3


def test_a_write_failure_is_reported_but_the_cli_still_starts(picker, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(select_language, "LANGUAGE_FILE", str(tmp_path))
    picker.keys.queued.append(b"\r")

    select_language.select_language()

    assert "Aviso: não foi possível salvar o idioma" in capsys.readouterr().out
    assert picker.calls[0][-1] == "pt"


# --- importación y arranque del script ------------------------------------


SELECT_FILE = Path(select_language.__file__).resolve()


def test_the_colors_are_enabled_on_a_posix_tty(monkeypatch):
    import io
    import runpy

    class Tty(io.StringIO):
        def isatty(self):
            return True

        def reconfigure(self, **kwargs):
            pass

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(select_language.os, "name", "posix")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(sys, "stdout", Tty())

    espacio = runpy.run_path(str(SELECT_FILE), run_name="select_posix_ansi")

    assert espacio["USE_ANSI"] is True
    assert espacio["RED"] == "\033[91m"
    assert espacio["RESET"] == "\033[0m"


def test_the_script_entrypoint_exits_cleanly_on_ctrl_c(monkeypatch, capsys):
    import builtins
    import runpy

    original = builtins.open

    def open_without_the_language_file(file, *args, **kwargs):
        if str(file).endswith(".language"):
            raise OSError("sin archivo")
        return original(file, *args, **kwargs)

    def interrupt(blocking=False):
        raise KeyboardInterrupt

    monkeypatch.setattr(builtins, "open", open_without_the_language_file)
    monkeypatch.setattr(keyboard, "key_available", lambda timeout=0: True)
    monkeypatch.setattr(keyboard, "read_key", interrupt)
    monkeypatch.setattr(keyboard, "raw_terminal", nullcontext)

    with pytest.raises(SystemExit) as fin:
        runpy.run_path(str(SELECT_FILE), run_name="__main__")

    assert fin.value.code == 0
    assert "Encerrando..." in capsys.readouterr().out
