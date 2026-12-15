# -*- coding: utf-8 -*-
"""Checks for ``cli.py`` that run without building the whole CLI.

The class itself starts WARP, OpenCode and the monitor, so the tests stay on the
two things that are pure: the argument parser and the translation table.
"""

import pytest

import cli


def test_no_arguments_means_ask_for_the_language():
    assert cli.parse_args([]) == (None, False)


@pytest.mark.parametrize("arg", ["--doctor", "-d", "--DOCTOR", "-D"])
def test_doctor_flag_is_recognised_in_any_case(arg):
    assert cli.parse_args([arg]) == (None, True)


@pytest.mark.parametrize("arg", ["pt", "en", "PT", "En"])
def test_language_is_recognised_in_any_case(arg):
    assert cli.parse_args([arg]) == (arg.lower(), False)


def test_unknown_arguments_are_ignored():
    assert cli.parse_args(["--nada", "es", "-x"]) == (None, False)


def test_the_last_language_wins():
    assert cli.parse_args(["en", "pt"]) == ("pt", False)


def test_language_and_doctor_combine_in_any_order():
    assert cli.parse_args(["en", "--doctor"]) == ("en", True)
    assert cli.parse_args(["-d", "pt"]) == ("pt", True)


def test_help_exits_without_reading_the_rest(capsys):
    with pytest.raises(SystemExit) as salida:
        cli.parse_args(["--help", "en"])

    assert salida.value.code == 0
    assert "python cli.py [pt|en] [--doctor]" in capsys.readouterr().out


def test_both_languages_share_the_same_keys():
    assert set(cli.TRANSLATIONS["pt"]) == set(cli.TRANSLATIONS["en"])


@pytest.mark.parametrize("lang", sorted(cli.TRANSLATIONS))
def test_no_translation_is_blank(lang):
    vacias = sorted(key for key, texto in cli.TRANSLATIONS[lang].items() if not texto.strip())

    assert vacias == []


# Etiquetas que draw_screen() y update_menu_options() piden por clave.
MENU_KEYS = (
    "connection",
    "opencode",
    "monitor",
    "rotations",
    "disconnected",
    "active",
    "stopped",
    "inactive",
    "unlocking",
    "new_chat",
    "start_opencode",
    "stop_opencode",
    "rotate_ip",
    "deep_reset",
    "help",
    "exit",
    "navigate",
)


@pytest.mark.parametrize("lang", sorted(cli.TRANSLATIONS))
def test_every_label_used_by_the_menu_exists(lang):
    faltantes = [key for key in MENU_KEYS if key not in cli.TRANSLATIONS[lang]]

    assert faltantes == []
