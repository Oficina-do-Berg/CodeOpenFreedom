# -*- coding: utf-8 -*-
"""Checks for the display helpers in ``utils.helpers``.

These are pure functions: no config, no network and no files are touched.
"""

import pytest

from utils.helpers import format_ip, format_status, truncate_text, validate_ip


def test_format_ip_keeps_a_known_ip():
    assert format_ip("1.2.3.4") == "1.2.3.4"


@pytest.mark.parametrize("missing", [None, ""])
def test_format_ip_falls_back_to_the_unknown_label(missing):
    assert format_ip(missing) == "Desconhecido"


def test_format_status_uses_one_icon_per_state():
    assert format_status(True) == "🟢 Conectado"
    assert format_status(False) == "🔴 Desconectado"


@pytest.mark.parametrize("ip", ["0.0.0.0", "127.0.0.1", "10.0.0.1", "255.255.255.255"])
def test_well_formed_ips_are_accepted(ip):
    assert validate_ip(ip) is True


@pytest.mark.parametrize(
    "ip",
    ["", "1.2.3", "1.2.3.4.5", "1.2.3.256", "1..2.3", "a.b.c.d", "1.2.3.-4"],
)
def test_malformed_ips_are_rejected(ip):
    assert validate_ip(ip) is False


def test_truncate_keeps_short_text_untouched():
    assert truncate_text("curto", 10) == "curto"


def test_truncate_keeps_text_at_the_limit_untouched():
    text = "x" * 50

    assert truncate_text(text) == text


def test_truncate_cuts_long_text_and_respects_the_limit():
    result = truncate_text("a" * 60, 50)

    assert result == "a" * 47 + "..."
    assert len(result) == 50
