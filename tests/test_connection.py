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


class FakeClock:
    """Reloj falso: dormir avanza el tiempo en vez de esperar."""

    def __init__(self, now=1000.0):
        self.now = now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def ok(stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode=0, stdout=stdout, stderr=stderr)


def fail(stderr="boom", stdout=""):
    return subprocess.CompletedProcess([], returncode=1, stdout=stdout, stderr=stderr)


class FakeWarp:
    """``warp-cli`` falso: guarda las llamadas y responde según un guion.

    Una respuesta puede ser un ``CompletedProcess``, una lista de ellos (se
    consume en orden y el último se repite) o una función sin argumentos.
    """

    def __init__(self, answers=None, default=None):
        self.calls = []
        self.timeouts = []
        self.answers = dict(answers or {})
        self.default = ok() if default is None else default

    def __call__(self, args, timeout=10):
        self.calls.append(list(args))
        self.timeouts.append(timeout)

        value = self.answers.get(" ".join(args), self.default)
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        if callable(value):
            value = value()
        return value

    def called(self, *args):
        return list(args) in self.calls


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(connection_module.time, "time", fake.time)
    monkeypatch.setattr(connection_module.time, "sleep", fake.sleep)
    return fake


def build(config=None, opencode=None):
    return ConnectionManager(FakeConfig(config or {}), opencode_manager=opencode)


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


def test_a_trace_without_the_ip_field_is_an_error(monkeypatch):
    monkeypatch.setattr(
        connection_module.requests,
        "get",
        lambda url, proxies=None, timeout=None: FakeResponse("warp=on\n"),
    )

    assert build().get_current_ip(use_proxy=False) is None


# --- warp_call / check_warp_installed ------------------------------------


def test_warp_call_reports_a_timeout_instead_of_raising(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(connection_module.subprocess, "run", fake_run)
    resultado = build().warp_call(["status"], timeout=5)

    assert resultado.returncode == 1
    assert resultado.stderr == "timeout"


def test_warp_call_turns_any_other_error_into_a_failed_result(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise RuntimeError("sin daemon")

    monkeypatch.setattr(connection_module.subprocess, "run", fake_run)
    resultado = build().warp_call(["status"])

    assert resultado.returncode == 1
    assert resultado.stderr == "sin daemon"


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


def test_disconnect_with_warp_delegates_to_the_warp_path():
    manager = build()
    manager.current_method = "WARP"
    manager.disconnect_warp = lambda: (True, "warp desconectado")

    assert manager.disconnect() == (True, "warp desconectado")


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


# --- connect_warp / disconnect_warp -------------------------------------


def test_connect_warp_stops_when_the_binary_is_missing():
    manager = build()
    manager.check_warp_installed = lambda: False

    okv, mensaje = manager.connect_warp()

    assert okv is False
    assert mensaje == "WARP não está instalado"


def test_connect_warp_publishes_the_ip_that_warp_up_validated():
    manager = build()
    manager.check_warp_installed = lambda: True

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    okv, mensaje = manager.connect_warp()

    assert okv is True
    assert mensaje == "Conectado via WARP - IP: 2.2.2.2"


def test_connect_warp_reports_when_the_trace_never_validates():
    manager = build()
    manager.check_warp_installed = lambda: True
    manager.warp_up = lambda: False

    okv, mensaje = manager.connect_warp()

    assert okv is False
    assert "trace" in mensaje


def test_connect_warp_reports_an_exception_instead_of_raising():
    manager = build()
    manager.check_warp_installed = lambda: True

    def boom():
        raise RuntimeError("daemon morto")

    manager.warp_up = boom

    okv, mensaje = manager.connect_warp()

    assert okv is False
    assert mensaje == "daemon morto"


def test_warp_up_warns_when_the_initial_connect_reports_an_error(clock):
    manager = build()
    manager.warp_call = FakeWarp(
        {
            "connect": fail("daemon lento"),
            "status": ok("Status update: Connected\n"),
        }
    )
    manager.get_current_ip = lambda use_proxy=True: "4.4.4.4"

    assert manager.warp_up() is True
    assert manager.current_ip == "4.4.4.4"
    assert manager.current_method == "WARP"


def test_disconnect_warp_clears_the_state_on_success():
    manager = build()
    manager.current_method = "WARP"
    manager.proxy_url = "http://127.0.0.1:40000"
    manager.current_ip = "1.2.3.4"
    manager.warp_call = FakeWarp()

    okv, mensaje = manager.disconnect_warp()

    assert okv is True
    assert mensaje == "WARP desconectado"
    assert manager.current_method is None
    assert manager.proxy_url is None
    assert manager.current_ip is None
    assert manager.warp_call.calls == [["disconnect"]]


def test_disconnect_warp_reports_the_error_but_still_clears_the_state():
    manager = build()
    manager.current_method = "WARP"
    manager.proxy_url = "http://127.0.0.1:40000"
    manager.warp_call = FakeWarp({"disconnect": fail("not connected")})

    okv, mensaje = manager.disconnect_warp()

    assert okv is False
    assert "not connected" in mensaje
    assert manager.current_method is None
    assert manager.proxy_url is None


def test_disconnect_warp_reports_an_exception_instead_of_raising():
    manager = build()

    def boom(args, timeout=10):
        raise RuntimeError("cli sumiu")

    manager.warp_call = boom

    okv, mensaje = manager.disconnect_warp()

    assert okv is False
    assert mensaje == "cli sumiu"


# --- warp_up ------------------------------------------------------------


def test_warp_up_reuses_the_existing_registration(clock):
    manager = build({"warp_port": 45678})
    manager.warp_call = FakeWarp(
        {
            "registration show": ok("Registered: yes"),
            "status": ok("Connected"),
        }
    )
    manager.get_current_ip = lambda use_proxy=True: "3.3.3.3"

    assert manager.warp_up() is True

    assert not manager.warp_call.called("registration", "new")
    assert manager.warp_call.called("tunnel", "protocol", "set", "MASQUE")
    assert manager.warp_call.called("mode", "proxy")
    assert manager.warp_call.called("proxy", "port", "45678")
    assert manager.current_method == "WARP"
    assert manager.proxy_url == "http://127.0.0.1:45678"
    assert manager.current_ip == "3.3.3.3"


def test_warp_up_creates_a_registration_when_it_is_missing(clock):
    manager = build()
    manager.warp_call = FakeWarp(
        {
            "registration show": ok("Registration Missing"),
            "registration new": ok(),
            "status": ok("Connected"),
        }
    )
    manager.get_current_ip = lambda use_proxy=True: "4.4.4.4"

    assert manager.warp_up() is True
    assert manager.warp_call.called("registration", "new")
    assert manager.warp_call.timeouts[manager.warp_call.calls.index(["registration", "new"])] == 15


def test_warp_up_fails_when_the_new_registration_fails(clock):
    manager = build()
    manager.warp_call = FakeWarp(
        {
            "registration show": ok("Missing"),
            "registration new": fail("backend down"),
        }
    )

    assert manager.warp_up() is False
    assert not manager.warp_call.called("mode", "proxy")


def test_warp_up_fails_when_proxy_mode_is_rejected(clock):
    manager = build()
    manager.warp_call = FakeWarp({"mode proxy": fail("not allowed")})

    assert manager.warp_up() is False
    assert not manager.warp_call.called("proxy", "port", "40000")
    assert manager.proxy_url is None


def test_warp_up_fails_when_the_proxy_port_is_rejected(clock):
    manager = build({"warp_port": 40123})
    manager.warp_call = FakeWarp({"proxy port 40123": fail("port busy")})

    assert manager.warp_up() is False
    assert not manager.warp_call.called("connect")
    assert manager.proxy_url is None


def test_warp_up_gives_up_after_the_status_poll(clock):
    manager = build()
    manager.warp_call = FakeWarp(
        {"registration show": ok("ok")},
        default=ok("Disconnected"),
    )

    assert manager.warp_up() is False
    assert manager.warp_call.calls.count(["status"]) == 25
    assert manager.proxy_url is None
    assert manager.current_method is None
    assert clock.now == 1025.0


def test_warp_up_fails_when_the_proxy_never_passes_the_trace(clock):
    manager = build()
    manager.warp_call = FakeWarp({"status": ok("Connected")})
    llamadas = []

    def no_ip(use_proxy=True):
        llamadas.append(use_proxy)
        return None

    manager.get_current_ip = no_ip

    assert manager.warp_up() is False
    assert llamadas == [True] * 6
    assert manager.current_ip is None


# --- rotate_warp_ip -----------------------------------------------------


def test_rotate_warp_ip_returns_true_only_with_a_different_address(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp(
        {
            "registration show": ok("Missing"),
            "registration new": ok(),
        }
    )

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is True
    assert mensaje == "IP rotacionado para 2.2.2.2"
    assert manager.warp_call.called("disconnect")
    assert manager.warp_call.called("registration", "delete")
    assert manager.warp_call.called("registration", "new")


def test_rotate_warp_ip_reads_the_old_address_from_the_proxy(clock):
    manager = build()
    manager.proxy_url = "http://127.0.0.1:40000"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})
    manager.get_current_ip = lambda use_proxy=True: "1.1.1.1"

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is True
    assert mensaje == "IP rotacionado para 2.2.2.2"


def test_rotate_warp_ip_refuses_an_unchanged_address(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})
    manager.warp_up = lambda: True

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is False
    assert mensaje == "IP não mudou após 1 tentativas (mantido: 1.1.1.1)"


def test_rotate_warp_ip_retries_an_unchanged_address_when_allowed(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})
    ips = iter(["1.1.1.1", "2.2.2.2"])

    def fake_warp_up():
        manager.current_ip = next(ips)
        return True

    manager.warp_up = fake_warp_up

    okv, mensaje = manager.rotate_warp_ip(max_attempts=2)

    assert okv is True
    assert mensaje == "IP rotacionado para 2.2.2.2"
    assert manager.warp_call.calls.count(["registration", "new"]) == 2


def test_rotate_warp_ip_fails_when_the_registration_never_comes_back(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp(
        {
            "registration show": ok("Missing"),
            "registration new": [fail("busy"), fail("busy")],
        }
    )
    manager.warp_up = lambda: True

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is False
    assert mensaje == "Falha ao obter novo IP após 1 tentativas"
    # Un reintento extra de "registration new" por intento.
    assert manager.warp_call.calls.count(["registration", "new"]) == 2


def test_rotate_warp_ip_fails_when_the_proxy_does_not_come_back(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})
    manager.warp_up = lambda: False

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is False
    assert mensaje == "Falha ao obter novo IP após 1 tentativas"


def test_rotate_warp_ip_survives_an_exception(clock):
    manager = build()
    manager.current_ip = "1.1.1.1"

    def boom(args, timeout=10):
        raise RuntimeError("cli caiu")

    manager.warp_call = boom

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is False
    assert mensaje == "Falha ao obter novo IP após 1 tentativas"


def test_rotate_warp_ip_restarts_the_opencode_service(clock):
    class FakeOpencode:
        def __init__(self, supports=True, restart=True):
            self.supports = supports
            self.restart_result = restart
            self.restarted = []

        def supports_service(self):
            return self.supports

        def restart_service(self, proxy_url=None):
            self.restarted.append(proxy_url)
            return self.restart_result

    opening = FakeOpencode()
    manager = build(opencode=opening)
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    okv, _ = manager.rotate_warp_ip()

    assert okv is True
    assert opening.restarted == [manager.proxy_url]


def test_rotate_warp_ip_succeeds_even_if_the_service_restart_fails(clock):
    class FakeOpencode:
        def supports_service(self):
            return True

        def restart_service(self, proxy_url=None):
            return False

    manager = build(opencode=FakeOpencode())
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    okv, mensaje = manager.rotate_warp_ip()

    assert okv is True
    assert mensaje == "IP rotacionado para 2.2.2.2"


def test_rotate_warp_ip_does_not_restart_a_service_less_opencode(clock):
    class FakeOpencode:
        def __init__(self):
            self.restarted = False

        def supports_service(self):
            return False

        def restart_service(self, proxy_url=None):
            self.restarted = True
            return True

    opening = FakeOpencode()
    manager = build(opencode=opening)
    manager.current_ip = "1.1.1.1"
    manager.warp_call = FakeWarp({"registration show": ok("Missing")})

    def fake_warp_up():
        manager.current_ip = "2.2.2.2"
        return True

    manager.warp_up = fake_warp_up

    assert manager.rotate_warp_ip()[0] is True
    assert opening.restarted is False


# --- connect_direct / connect -------------------------------------------


def test_connect_direct_asks_the_trace_without_the_proxy():
    manager = build()
    manager.proxy_url = "http://127.0.0.1:40000"
    llamadas = []

    def fake_get_current_ip(use_proxy=True):
        llamadas.append(use_proxy)
        return "9.9.9.9"

    manager.get_current_ip = fake_get_current_ip

    okv, mensaje = manager.connect_direct()

    assert okv is True
    assert mensaje == "Conexão direta ativa"
    assert llamadas == [False]
    assert manager.current_method == "Direct"
    assert manager.proxy_url is None
    assert manager.current_ip == "9.9.9.9"


@pytest.mark.parametrize("method", ["warp", "WARP", "Warp"])
def test_connect_dispatches_warp_regardless_of_the_case(method):
    manager = build()
    manager.connect_warp = lambda: (True, "warp")

    assert manager.connect(method) == (True, "warp")


@pytest.mark.parametrize("method", ["direct", "DIRECT", "Direct"])
def test_connect_dispatches_direct_regardless_of_the_case(method):
    manager = build()
    manager.connect_direct = lambda: (True, "direct")

    assert manager.connect(method) == (True, "direct")

