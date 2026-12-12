# -*- coding: utf-8 -*-
"""Checks for ``core.connection`` that never touch the real network or WARP.

Everything here runs against a fake config and stubbed ``requests``/``subprocess``
so the suite works offline, without ``warp-cli`` and without changing routes.
"""

import subprocess

import pytest

import core.connection as connection_module
from core.connection import ConnectionManager

CLOUDFLARE_TRACE = "https://www.cloudflare.com/cdn-cgi/trace"


class FakeConfig(dict):
    """Config mínima: el código sólo usa ``.get``."""


class FakeResponse:
    def __init__(self, text="", status_code=200):
        self.text = text
        self.status_code = status_code


def build(config=None):
    return ConnectionManager(FakeConfig(config or {}))


# --- _parse_trace ---------------------------------------------------------


def test_trace_gives_ip_and_warp():
    assert ConnectionManager._parse_trace("ip=1.2.3.4\nwarp=on\nts=1\n") == ("1.2.3.4", "on")


def test_trace_order_does_not_matter():
    assert ConnectionManager._parse_trace("warp=plus\nip=2001:db8::1") == ("2001:db8::1", "plus")


def test_trace_from_crlf_text_keeps_the_values_clean():
    ip, warp = ConnectionManager._parse_trace("ip=1.2.3.4\r\nwarp=off\r\n")

    assert ip == "1.2.3.4"
    assert warp == "off"


def test_trace_with_spaces_around_the_value_is_stripped():
    assert ConnectionManager._parse_trace("ip= 1.2.3.4 \nwarp= on ") == ("1.2.3.4", "on")


@pytest.mark.parametrize("text", ["", None, "warp=on\n", "só lixo\n"])
def test_trace_without_ip_returns_none(text):
    ip, warp = ConnectionManager._parse_trace(text)

    assert ip is None
    assert warp == ("on" if text == "warp=on\n" else None)


# --- _trace_urls ----------------------------------------------------------


def test_configured_url_comes_first_and_the_trace_is_the_fallback():
    assert build({"check_ip_url": "https://ejemplo/ip"})._trace_urls() == [
        "https://ejemplo/ip",
        CLOUDFLARE_TRACE,
    ]


def test_the_default_url_is_not_repeated():
    assert build({"check_ip_url": CLOUDFLARE_TRACE})._trace_urls() == [CLOUDFLARE_TRACE]


@pytest.mark.parametrize("config", [{}, {"check_ip_url": ""}, {"check_ip_url": None}])
def test_without_a_configured_url_only_the_trace_is_used(config):
    assert build(config)._trace_urls() == [CLOUDFLARE_TRACE]


# --- _ip_key --------------------------------------------------------------


def test_ip_key_of_nothing_is_empty():
    assert ConnectionManager._ip_key(None) == ""
    assert ConnectionManager._ip_key("") == ""


def test_ip_key_normalizes_ipv4():
    assert ConnectionManager._ip_key(" 1.2.3.4 ") == "1.2.3.4"


def test_ip_key_unwraps_an_ipv4_mapped_address():
    # ::ffff:1.2.3.4 es un IPv4 disfrazado: si se recortara por /64, todos
    # esos valores darían "::/64" y dos IPs distintas parecerían iguales.
    assert ConnectionManager._ip_key("::ffff:1.2.3.4") == "1.2.3.4"
    assert ConnectionManager._ip_key("::ffff:1.2.3.4") != ConnectionManager._ip_key("::ffff:5.6.7.8")


def test_ip_key_compares_ipv6_by_slash_64():
    uno = ConnectionManager._ip_key("2001:db8:1:2:3:4:5:6")
    otro = ConnectionManager._ip_key("2001:db8:1:2::9")

    assert uno == otro == "2001:db8:1:2::/64"


def test_ip_key_drops_the_zone_id():
    assert ConnectionManager._ip_key("fe80::1%eth0") == "fe80::/64"


def test_ip_key_keeps_an_unparsable_value_as_lowercase():
    assert ConnectionManager._ip_key("NO-ES-IP") == "no-es-ip"


# --- get_current_ip -------------------------------------------------------


def test_direct_connection_returns_the_trace_ip(monkeypatch):
    llamadas = []

    def fake_get(url, proxies=None, timeout=None):
        llamadas.append((url, proxies))
        return FakeResponse("ip=1.2.3.4\nwarp=off\n")

    monkeypatch.setattr(connection_module.requests, "get", fake_get)

    assert build().get_current_ip(use_proxy=False) == "1.2.3.4"
    assert llamadas == [(CLOUDFLARE_TRACE, None)]


def test_a_failing_url_falls_back_to_the_trace(monkeypatch):
    respuestas = []

    def fake_get(url, proxies=None, timeout=None):
        if "ejemplo" in url:
            respuestas.append(url)
            raise OSError("sin red")
        respuestas.append(url)
        return FakeResponse("ip=5.6.7.8\nwarp=on\n")

    monkeypatch.setattr(connection_module.requests, "get", fake_get)
    manager = build({"check_ip_url": "https://ejemplo/ip"})

    assert manager.get_current_ip(use_proxy=False) == "5.6.7.8"
    assert respuestas == ["https://ejemplo/ip", CLOUDFLARE_TRACE]


def test_an_http_error_also_falls_back(monkeypatch):
    def fake_get(url, proxies=None, timeout=None):
        if url != CLOUDFLARE_TRACE:
            return FakeResponse("nada", status_code=500)
        return FakeResponse("ip=9.9.9.9\n")

    monkeypatch.setattr(connection_module.requests, "get", fake_get)
    manager = build({"check_ip_url": "https://ejemplo/ip"})

    assert manager.get_current_ip() == "9.9.9.9"


def test_with_a_proxy_a_trace_without_warp_is_rejected_at_once(monkeypatch):
    llamadas = []

    def fake_get(url, proxies=None, timeout=None):
        llamadas.append(proxies)
        return FakeResponse("ip=1.2.3.4\nwarp=off\n")

    monkeypatch.setattr(connection_module.requests, "get", fake_get)
    manager = build({"check_ip_url": "https://ejemplo/ip"})
    manager.proxy_url = "http://127.0.0.1:40000"

    assert manager.get_current_ip(use_proxy=True) is None
    # Una segunda URL no puede cambiar el warp= del mismo túnel.
    assert len(llamadas) == 1
    assert llamadas[0] == {"http": manager.proxy_url, "https": manager.proxy_url}


def test_with_a_proxy_warp_on_is_accepted(monkeypatch):
    monkeypatch.setattr(
        connection_module.requests,
        "get",
        lambda url, proxies=None, timeout=None: FakeResponse("ip=1.2.3.4\nwarp=on\n"),
    )
    manager = build()
    manager.proxy_url = "http://127.0.0.1:40000"

    assert manager.get_current_ip() == "1.2.3.4"


def test_every_url_failing_returns_none(monkeypatch):
    def fake_get(url, proxies=None, timeout=None):
        raise OSError("sin red")

    monkeypatch.setattr(connection_module.requests, "get", fake_get)

    assert build().get_current_ip() is None


# --- warp_call / check_warp_installed ------------------------------------


def test_warp_call_reports_a_timeout_instead_of_raising(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(connection_module.subprocess, "run", fake_run)
    resultado = build().warp_call(["status"], timeout=5)

    assert resultado.returncode == 1
    assert resultado.stderr == "timeout"


def test_warp_call_uses_accept_tos_only_on_windows(monkeypatch):
    comandos = []

    def fake_run(cmd, **kwargs):
        comandos.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(connection_module.subprocess, "run", fake_run)
    monkeypatch.setattr(connection_module.os, "name", "nt")

    build().warp_call(["status"])

    assert comandos == [["warp-cli", "--accept-tos", "status"]]


def test_check_warp_installed_is_false_when_the_binary_is_missing(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise FileNotFoundError(cmd)

    monkeypatch.setattr(connection_module.subprocess, "run", fake_run)

    assert build().check_warp_installed() is False


def test_check_warp_installed_reads_the_return_code(monkeypatch):
    monkeypatch.setattr(
        connection_module.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, returncode=0),
    )

    assert build().check_warp_installed() is True


# --- connect / disconnect / status --------------------------------------


def test_an_unsupported_method_is_reported_without_touching_anything():
    ok, mensaje = build().connect("tor")

    assert ok is False
    assert "não suportado" in mensaje


def test_disconnect_without_warp_only_clears_the_state():
    manager = build()
    manager.current_method = "Direct"
    manager.proxy_url = "http://127.0.0.1:40000"

    ok, mensaje = manager.disconnect()

    assert ok is True
    assert mensaje == "Desconectado"
    assert manager.current_method is None
    assert manager.proxy_url is None


def test_status_marks_connected_only_when_a_method_is_set():
    manager = build()

    assert manager.get_status()["connected"] is False

    manager.current_method = "WARP"
    manager.current_ip = "1.2.3.4"

    estado = manager.get_status()
    assert estado == {
        "method": "WARP",
        "ip": "1.2.3.4",
        "proxy_url": None,
        "connected": True,
    }
