# -*- coding: utf-8 -*-
"""Checks for ``main``: sólo delega en el selector y cubre Ctrl+C."""

import pytest

import main


def test_main_hands_control_to_the_picker(monkeypatch):
    llamadas = []
    monkeypatch.setattr(main, "select_language", lambda: llamadas.append("pick"))

    main.main()

    assert llamadas == ["pick"]


def test_ctrl_c_says_goodbye_and_exits_clean(monkeypatch, capsys):
    def interrumpir():
        raise KeyboardInterrupt

    monkeypatch.setattr(main, "select_language", interrumpir)

    with pytest.raises(SystemExit) as salida:
        main.main()

    assert salida.value.code == 0
    assert "Encerrando..." in capsys.readouterr().out
