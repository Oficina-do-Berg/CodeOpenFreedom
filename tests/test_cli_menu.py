# -*- coding: utf-8 -*-
"""Checks for ``CodeOpenCLI`` con cada gestor del núcleo reemplazado por un falso.

La clase real arranca WARP, OpenCode y el monitor, así que las pruebas inyectan
suplentes a través de ``cli.Config`` y compañía. Lo que se ejercita es la lógica
del menú: etiquetas, navegación, confirmaciones y las ramas del reset profundo.
"""

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

import cli
import core
from utils import keyboard


class FakeConfig:
    def __init__(self, base=None):
        self.values = {"auto_rotate": True, "connection_method": "WARP", "hunt_max": 4}
        self.config_file = Path(base or ".") / "config.json"

    def get(self, key, default=None):
        return self.values.get(key, default)


class FakeOpenCode:
    def __init__(self, config=None):
        self.running = False
        self.supports = False
        self.start_ok = True
        self.opencode_path = "/usr/bin/opencode"
        self.credentials = 2
        self.calls = []

    def is_running(self, only_dir=None):
        self.calls.append("is_running")
        return self.running

    def start(self, proxy_url=None, continue_session=True):
        self.calls.append(("start", proxy_url, continue_session))
        return self.start_ok

    def stop(self):
        self.calls.append("stop")
        self.running = False
        return True

    def supports_service(self):
        return self.supports

    def restart_service(self, proxy_url):
        self.calls.append(("restart_service", proxy_url))

    def stop_service(self):
        self.calls.append("stop_service")

    def find_opencode(self):
        return self.opencode_path

    def find_running_pid(self):
        return 111 if self.opencode_path else None

    def find_service_pid(self):
        return 222 if self.opencode_path else None

    def latest_session(self):
        return ("ses_1", "model-x", "/proyecto")

    def get_data_folder(self):
        return Path("/datos")

    def get_auth_file(self):
        return Path("/auth.json")

    def get_credential_count(self):
        return self.credentials

    def get_cache_folder(self):
        return "/cache"

    def get_auth_backup_root(self):
        return Path("/backup")

    def _desktop_dir(self):
        return Path("/desktop")


class FakeConnection:
    def __init__(self, config=None, opencode=None):
        self.warp_installed = True
        self.warp_cli = "warp-cli"
        self.proxy_url = "http://127.0.0.1:40000"
        self.calls = []

    def check_warp_installed(self):
        return self.warp_installed

    def warp_call(self, args, timeout=8):
        self.calls.append("warp_call")
        return SimpleNamespace(stdout="Status update: Connected\n", stderr="")

    def get_current_ip(self, use_proxy=True):
        self.calls.append("get_current_ip")
        return "9.9.9.9"


class FakeRotator:
    def __init__(self, connection=None, config=None, opencode=None):
        self.result = True
        self.calls = []

    def rotate(self, deep_reset=False):
        self.calls.append(deep_reset)
        return self.result


class FakeMonitor:
    def __init__(self, config=None):
        self.monitoring = False
        self.calls = []

    def is_monitoring(self):
        return self.monitoring

    def start(self):
        self.calls.append("start")
        self.monitoring = True

    def stop(self):
        self.calls.append("stop")
        self.monitoring = False


class FakeOrchestrator:
    def __init__(self, connection=None, opencode=None, rotator=None, monitor=None, config=None):
        self.connection = connection
        self.opencode = opencode
        self.rotator = rotator
        self.monitor = monitor
        self.config = config
        self.working_dir = "/proyecto"
        self.is_unlocking = False
        self.start_ok = True
        self.calls = []
        self.started = 0
        self.statuses = []
        self.status = {
            "connection": {"connected": False, "method": "WARP", "ip": ""},
            "opencode_running": False,
            "monitoring": False,
            "is_unlocking": False,
            "rotation_count": 0,
        }

    def get_status(self):
        self.calls.append("get_status")
        self.started += 1
        if self.statuses:
            return dict(self.statuses.pop(0))
        return dict(self.status)

    def start_full_flow(self, fresh=False):
        self.calls.append(("start_full_flow", fresh))
        return self.start_ok

    def stop_flow(self):
        self.calls.append("stop_flow")
        if self.monitor is not None:
            self.monitor.monitoring = False
        if self.opencode is not None:
            self.opencode.running = False

    def reset_streak(self):
        self.calls.append("reset_streak")


class Keys:
    """Cola de teclas: ``read_key`` devuelve lo encolado y cuenta los drenados."""

    def __init__(self):
        self.queued = []
        self.flushes = 0
        self.reads = []

    def read_key(self, blocking=False):
        self.reads.append(blocking)
        if self.queued:
            return self.queued.pop(0)
        return b""

    def flush_keys(self):
        self.flushes += 1


def _install(monkeypatch):
    monkeypatch.setattr(cli, "Config", FakeConfig)
    monkeypatch.setattr(cli, "OpenCodeManager", FakeOpenCode)
    monkeypatch.setattr(cli, "ConnectionManager", FakeConnection)
    monkeypatch.setattr(cli, "IPRotator", FakeRotator)
    monkeypatch.setattr(cli, "LogMonitor", FakeMonitor)
    monkeypatch.setattr(cli, "Orchestrator", FakeOrchestrator)
    monkeypatch.setattr(cli, "USE_ANSI", True)


@pytest.fixture
def build(monkeypatch):
    def _build(lang="pt"):
        _install(monkeypatch)
        return cli.CodeOpenCLI(lang=lang)

    return _build


@pytest.fixture
def app(build, monkeypatch, tmp_path):
    inst = build()
    # El doctor escribe/lee config: que caiga en tmp_path y no en el repo.
    inst.config.config_file = tmp_path / "config.json"
    keys = Keys()
    dormidas = []
    monkeypatch.setattr(cli, "key_available", lambda timeout=0: bool(keys.queued))
    monkeypatch.setattr(cli, "read_key", keys.read_key)
    monkeypatch.setattr(cli, "flush_keys", keys.flush_keys)
    monkeypatch.setattr(cli, "time", SimpleNamespace(sleep=dormidas.append))
    inst.clear_screen = lambda: None
    return SimpleNamespace(
        cli=inst,
        config=inst.config,
        opencode=inst.opencode,
        connection=inst.connection,
        rotator=inst.rotator,
        monitor=inst.monitor,
        orchestrator=inst.orchestrator,
        keys=keys,
        slept=dormidas,
    )


# --- constructor y etiquetas ----------------------------------------------


def test_the_menu_starts_on_the_first_option_in_portuguese(build):
    inst = build()

    assert inst.lang == "pt"
    assert inst.current_option == 0
    assert [label for label, _ in inst.menu_options][0] == "INICIAR OPENCODE"
    assert len(inst.menu_options) == 6


def test_english_changes_every_label(build):
    inst = build("en")

    assert inst.lang == "en"
    assert [label for label, _ in inst.menu_options] == [
        "START OPENCODE",
        "NEW CHAT (NEW IP + NEW SESSION)",
        "ROTATE IP",
        "DEEP RESET",
        "HELP",
        "EXIT",
    ]


@pytest.mark.parametrize("lang", ["es", "", None, "PT"])
def test_an_unknown_language_falls_back_to_portuguese(build, lang):
    inst = build(lang)

    assert inst.lang == "pt"


def test_the_toggle_label_follows_the_process_state(build):
    inst = build()

    assert inst.menu_options[0][0] == "INICIAR OPENCODE"

    inst.opencode.running = True
    inst.update_menu_options()
    assert inst.menu_options[0][0] == "PARAR OPENCODE"

    inst.orchestrator.is_unlocking = True
    inst.update_menu_options()
    assert inst.menu_options[0][0] == "DESBLOQUEANDO..."


def test_the_highlight_returns_to_the_top_when_the_menu_shrinks(build):
    inst = build()
    inst.current_option = 99

    inst.update_menu_options()

    assert inst.current_option == 0


def test_t_returns_the_key_when_there_is_no_translation(build):
    inst = build("en")

    assert inst.t("exit") == "EXIT"
    assert inst.t("inexistente") == "inexistente"


def test_clear_screen_uses_ansi_when_available(app, capsys):
    del app.cli.clear_screen

    app.cli.clear_screen()

    assert capsys.readouterr().out == "\033[2J\033[H"


@pytest.mark.parametrize(("name", "esperado"), [("nt", "cls"), ("posix", "clear")])
def test_clear_screen_without_ansi_shells_out(app, monkeypatch, name, esperado):
    vistos = []
    del app.cli.clear_screen
    monkeypatch.setattr(cli, "USE_ANSI", False)
    monkeypatch.setattr(cli.os, "name", name)
    monkeypatch.setattr(cli.os, "system", vistos.append)

    app.cli.clear_screen()

    assert vistos == [esperado]


# --- get_key ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("tecla", "esperado"),
    [
        (b"\r", "enter"),
        (b"\x1b", "esc"),
        (b"\x00H", "up"),
        (b"\xe0H", "up"),
        (b"\x00P", "down"),
        (b"\xe0P", "down"),
        (b"w", "up"),
        (b"W", "up"),
        (b"s", "down"),
        (b"S", "down"),
        (b"x", None),
        (b"\t", None),
    ],
)
def test_get_key_maps_the_terminal_codes(app, tecla, esperado):
    app.keys.queued.append(tecla)

    assert app.cli.get_key() == esperado


def test_get_key_returns_nothing_without_a_pending_key(app):
    assert app.cli.get_key() is None
    assert app.keys.flushes == 0


def test_get_key_drains_the_buffer_after_a_recognised_key(app):
    app.keys.queued.extend([b"w", b"s", b"\r"])

    app.cli.get_key()
    app.cli.get_key()
    app.cli.get_key()

    assert app.keys.flushes == 3


# --- main_menu -------------------------------------------------------------


def _record_draws(inst):
    dibujos = []
    inst.draw_screen = lambda: dibujos.append(inst.current_option)
    return dibujos


def test_escape_leaves_the_menu(app):
    dibujos = _record_draws(app.cli)
    salidas = []
    app.cli.exit_app = lambda: salidas.append("exit")
    app.keys.queued.append(b"\x1b")

    app.cli.main_menu()

    assert salidas == ["exit"]
    assert len(dibujos) == 1


def test_enter_on_exit_leaves_the_menu(app):
    dibujos = _record_draws(app.cli)
    salidas = []
    app.cli.exit_app = lambda: salidas.append("exit")
    app.cli.update_menu_options()
    app.cli.current_option = 5
    app.keys.queued.extend([b"\r", b"\x1b"])

    app.cli.main_menu()

    assert salidas == ["exit"]
    assert dibujos == [5]


def test_enter_runs_the_highlighted_action(app):
    llamadas = []
    app.cli.new_chat = lambda: llamadas.append("new_chat")
    app.cli.exit_app = lambda: llamadas.append("exit")
    app.cli.update_menu_options()
    _record_draws(app.cli)
    app.keys.queued.extend([b"s", b"\r", b"\x1b"])

    app.cli.main_menu()

    assert llamadas == ["new_chat", "exit"]


def test_up_from_the_first_option_wraps_to_the_last(app):
    llamadas = []
    app.cli.new_chat = lambda: llamadas.append("new_chat")
    app.cli.exit_app = lambda: llamadas.append("exit")
    app.cli.update_menu_options()
    _record_draws(app.cli)
    app.keys.queued.extend([b"w", b"\r", b"\x1b"])

    app.cli.main_menu()

    assert llamadas == ["exit"]


def test_down_wraps_from_the_last_option_to_the_first(app):
    llamadas = []
    app.cli.toggle_opencode = lambda: llamadas.append("toggle")
    app.cli.exit_app = lambda: llamadas.append("exit")
    app.cli.update_menu_options()
    app.cli.current_option = 5
    _record_draws(app.cli)
    app.keys.queued.extend([b"s", b"\r", b"\x1b"])

    app.cli.main_menu()

    assert llamadas == ["toggle", "exit"]


def test_unknown_keys_do_not_force_a_redraw(app):
    dibujos = _record_draws(app.cli)
    app.cli.exit_app = lambda: None
    app.keys.queued.extend([b"x", b"x", b"x", b"\x1b"])

    app.cli.main_menu()

    assert len(dibujos) == 1


def test_a_state_change_redraws_the_screen(app):
    dibujos = _record_draws(app.cli)
    app.cli.exit_app = lambda: None
    corriendo = dict(app.orchestrator.status)
    corriendo["opencode_running"] = True
    app.orchestrator.statuses = [dict(app.orchestrator.status), corriendo]
    app.keys.queued.extend([b"x", b"\x1b"])

    app.cli.main_menu()

    assert len(dibujos) == 2


# --- toggle_opencode ------------------------------------------------------


def test_toggle_waits_while_an_unlock_is_running(app, capsys):
    app.orchestrator.is_unlocking = True

    app.cli.toggle_opencode()

    assert app.slept == [2]
    assert "Aguarde" in capsys.readouterr().out
    assert app.orchestrator.calls == []


def test_toggle_stops_everything_when_opencode_is_running(app, capsys):
    app.opencode.running = True

    app.cli.toggle_opencode()

    assert "stop_flow" in app.orchestrator.calls
    assert "OK - OpenCode e Monitoramento encerrados" in capsys.readouterr().out
    assert app.keys.reads == [True]
    assert app.cli.menu_options[0][0] == "INICIAR OPENCODE"


def test_toggle_stops_a_leftover_monitor_before_starting(app):
    app.monitor.monitoring = True

    app.cli.toggle_opencode()

    assert app.monitor.calls == ["stop"]
    assert ("start_full_flow", False) in app.orchestrator.calls


def test_toggle_reports_a_successful_start(app, capsys):
    app.cli.toggle_opencode()

    salida = capsys.readouterr().out
    assert "OK - OpenCode iniciado com sucesso!" in salida
    assert "ao atingir limites" in salida


def test_toggle_explains_a_missing_warp(app, capsys):
    app.orchestrator.start_ok = False
    app.connection.warp_installed = False

    app.cli.toggle_opencode()

    assert "Cloudflare WARP não foi encontrado" in capsys.readouterr().out


def test_toggle_explains_a_missing_opencode(app, capsys):
    app.orchestrator.start_ok = False
    app.opencode.opencode_path = None

    app.cli.toggle_opencode()

    assert "npm install -g @opencode/cli" in capsys.readouterr().out


def test_toggle_explains_a_warp_failure_on_windows(app, capsys, monkeypatch):
    monkeypatch.setattr(cli.os, "name", "nt")
    app.orchestrator.start_ok = False

    app.cli.toggle_opencode()

    assert "aplicativo Cloudflare WARP está ABERTO" in capsys.readouterr().out


def test_toggle_explains_a_warp_failure_on_linux(app, capsys, monkeypatch):
    monkeypatch.setattr(cli.os, "name", "posix")
    app.orchestrator.start_ok = False

    app.cli.toggle_opencode()

    assert "warp-cli funciona" in capsys.readouterr().out


# --- new_chat -------------------------------------------------------------


def test_new_chat_waits_while_an_unlock_is_running(app, capsys):
    app.orchestrator.is_unlocking = True

    app.cli.new_chat()

    assert app.slept == [2]
    assert "Aguarde" in capsys.readouterr().out
    assert app.orchestrator.calls == []


def test_new_chat_stops_the_current_session_first(app):
    app.opencode.running = True

    app.cli.new_chat()

    assert "stop_flow" in app.orchestrator.calls
    assert ("start_full_flow", True) in app.orchestrator.calls


def test_new_chat_reports_success(app, capsys):
    app.cli.new_chat()

    salida = capsys.readouterr().out
    assert "Conversa nova aberta com IP novo" in salida
    assert app.keys.reads == [True]


def test_new_chat_reports_failure(app, capsys):
    app.orchestrator.start_ok = False

    app.cli.new_chat()

    assert "Falha ao abrir a conversa nova" in capsys.readouterr().out


# --- rotate_ip ------------------------------------------------------------


def test_rotate_waits_while_an_unlock_is_running(app, capsys):
    app.orchestrator.is_unlocking = True

    app.cli.rotate_ip()

    assert app.slept == [2]
    assert "Aguarde" in capsys.readouterr().out
    assert app.rotator.calls == []


def test_rotate_stops_the_monitor_and_reports_success(app, capsys):
    app.cli.rotate_ip()

    assert app.monitor.calls == ["stop"]
    assert app.rotator.calls == [False]
    assert "reset_streak" in app.orchestrator.calls
    assert "IP rotacionado com sucesso" in capsys.readouterr().out
    assert "start" not in app.opencode.calls


def test_rotate_restarts_opencode_and_the_monitor(app):
    app.opencode.running = True

    app.cli.rotate_ip()

    assert "stop" in app.opencode.calls
    assert ("start", "http://127.0.0.1:40000", True) in app.opencode.calls
    assert app.monitor.calls == ["stop", "start"]


def test_rotate_respects_a_disabled_auto_rotate(app):
    app.opencode.running = True
    app.config.values["auto_rotate"] = False

    app.cli.rotate_ip()

    assert ("start", "http://127.0.0.1:40000", True) in app.opencode.calls
    assert app.monitor.calls == ["stop"]


def test_rotate_restarts_the_service_when_it_is_supported(app):
    app.opencode.supports = True

    app.cli.rotate_ip()

    assert ("restart_service", "http://127.0.0.1:40000") in app.opencode.calls


def test_a_failed_rotation_still_brings_opencode_back(app, capsys):
    app.rotator.result = False
    app.opencode.running = True

    app.cli.rotate_ip()

    assert "reset_streak" not in app.orchestrator.calls
    assert ("start", "http://127.0.0.1:40000", True) in app.opencode.calls
    assert "ERRO - Falha na rota" in capsys.readouterr().out


def test_a_failed_rotation_without_opencode_running_does_not_restart_it(app):
    app.rotator.result = False

    app.cli.rotate_ip()

    assert "start" not in app.opencode.calls


# --- deep_reset -----------------------------------------------------------


def test_deep_reset_waits_while_an_unlock_is_running(app, capsys):
    app.orchestrator.is_unlocking = True

    app.cli.deep_reset()

    assert app.slept == [2]
    assert "Aguarde" in capsys.readouterr().out
    assert app.rotator.calls == []


@pytest.mark.parametrize("tecla", [b"s", b"S", b"y", b"Y"])
def test_deep_reset_confirms_with_s_or_y(app, tecla, capsys):
    app.keys.queued.append(tecla)

    app.cli.deep_reset()

    assert app.rotator.calls == [True]
    assert "stop_service" in app.opencode.calls
    assert ("start", "http://127.0.0.1:40000", False) in app.opencode.calls
    assert app.monitor.calls == ["stop", "start"]
    assert "SUCESSO!" in capsys.readouterr().out


@pytest.mark.parametrize("tecla", [b"n", b"N", b"\r", b""])
def test_deep_reset_cancels_with_anything_else(app, tecla, capsys):
    app.keys.queued.append(tecla)

    app.cli.deep_reset()

    assert app.rotator.calls == []
    assert "Operacao cancelada" in capsys.readouterr().out


def test_a_failed_deep_reset_does_not_reopen_opencode(app, capsys):
    app.rotator.result = False
    app.keys.queued.append(b"s")

    app.cli.deep_reset()

    assert ("start", "http://127.0.0.1:40000", False) not in app.opencode.calls
    assert "ERRO - Verifique os logs" in capsys.readouterr().out


def test_deep_reset_restarts_the_service_when_it_is_supported(app):
    app.opencode.supports = True
    app.keys.queued.append(b"s")

    app.cli.deep_reset()

    assert ("restart_service", "http://127.0.0.1:40000") in app.opencode.calls


def test_deep_reset_stops_a_running_tui_before_rotating(app):
    app.opencode.running = True
    app.keys.queued.append(b"s")

    app.cli.deep_reset()

    assert "stop" in app.opencode.calls
    assert app.rotator.calls == [True]


def test_deep_reset_uses_the_local_snapshot_wording_off_windows(app, monkeypatch, capsys):
    escritorio = Path(app.opencode._desktop_dir())
    app.opencode._desktop_dir = lambda: escritorio
    monkeypatch.setattr(cli.os, "name", "posix")
    app.keys.queued.append(b"n")

    app.cli.deep_reset()

    assert "Remover snapshots locais de autenticação" in capsys.readouterr().out


def test_deep_reset_reports_when_opencode_cannot_be_reopened(app, capsys):
    app.opencode.start_ok = False
    app.keys.queued.append(b"s")

    app.cli.deep_reset()

    assert "Abra o OpenCode manualmente" in capsys.readouterr().out


# --- show_help ------------------------------------------------------------


def test_help_is_written_in_portuguese(app, capsys):
    app.cli.show_help()

    salida = capsys.readouterr().out
    assert "AJUDA - COMO USAR O CODEOPEN" in salida
    assert "RESET PROFUNDO" in salida
    assert app.keys.reads == [True]


def test_help_is_written_in_english(app, capsys):
    app.cli.lang = "en"

    app.cli.show_help()

    salida = capsys.readouterr().out
    assert "HELP - HOW TO USE CODEOPEN" in salida
    assert "REQUIREMENTS (WARP & PROXY PORT 40000)" in salida


def test_help_changes_its_warp_note_per_platform(app, capsys, monkeypatch):
    monkeypatch.setattr(cli.os, "name", "nt")
    app.cli.show_help()
    assert "OBRIGATÓRIO" in capsys.readouterr().out

    monkeypatch.setattr(cli.os, "name", "posix")
    app.cli.show_help()
    assert "comando warp-cli precisam estar instalados" in capsys.readouterr().out


def test_the_english_help_also_changes_its_warp_note(app, capsys, monkeypatch):
    app.cli.lang = "en"
    monkeypatch.setattr(cli.os, "name", "posix")

    app.cli.show_help()

    salida = capsys.readouterr().out
    assert "MANDATORY" not in salida
    assert "warp-cli must be installed and running" in salida


# --- draw_screen ----------------------------------------------------------


def _status(app, **cambios):
    nuevo = dict(app.orchestrator.status)
    nuevo.update(cambios)
    app.orchestrator.status = nuevo


def test_the_screen_shows_the_connection_and_the_counters(app, capsys):
    _status(
        app,
        connection={"connected": True, "method": "WARP", "ip": "1.2.3.4"},
        opencode_running=True,
        monitoring=True,
        rotation_count=3,
    )

    app.cli.draw_screen()

    salida = capsys.readouterr().out
    assert "WARP - 1.2.3.4" in salida
    assert "Rotacoes: 3" in salida
    assert "ATIVO" in salida


def test_the_screen_says_disconnected_and_inactive(app, capsys):
    app.cli.draw_screen()

    salida = capsys.readouterr().out
    assert "Desconectado" in salida
    assert "PARADO" in salida
    assert "INATIVO" in salida


def test_the_screen_announces_an_unlock(app, capsys):
    _status(app, is_unlocking=True)

    app.cli.draw_screen()

    salida = capsys.readouterr().out
    assert "DESBLOQUEANDO..." in salida
    assert "(Rotacionando IP e Retomando)" in salida


def test_the_screen_follows_the_selected_language(app, capsys):
    app.cli.lang = "en"

    app.cli.draw_screen()

    salida = capsys.readouterr().out
    assert "Connection:" in salida
    assert "Rotations: 0" in salida


def test_the_screen_marks_the_highlighted_option(app, capsys):
    app.cli.current_option = 2

    app.cli.draw_screen()

    salida = capsys.readouterr().out
    assert "> [ ROTACIONAR IP ]" in salida


# --- print_doctor ---------------------------------------------------------


def test_doctor_lists_everything_it_finds(app, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "Path", SimpleNamespace(home=lambda: tmp_path))
    logs = tmp_path / ".opencode-infinity-simple" / "logs"
    logs.mkdir(parents=True)
    (logs / "uno.log").write_text("x", encoding="utf-8")
    (logs / "dos.log").write_text("x", encoding="utf-8")
    app.config.config_file.write_text("{}", encoding="utf-8")

    app.cli.print_doctor()

    salida = capsys.readouterr().out
    assert "DIAGNOSTICO" in salida
    assert "2 arquivo(s)" in salida
    assert "warp-cli" in salida
    assert "Status update: Connected" in salida
    assert "IP direto     : 9.9.9.9" in salida
    assert "ses_1" in salida
    assert "2 em opencode.db" in salida


def test_doctor_marks_what_is_missing(app, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "Path", SimpleNamespace(home=lambda: tmp_path))
    app.connection.warp_installed = False
    app.opencode.opencode_path = None
    app.opencode.credentials = None

    app.cli.print_doctor()

    salida = capsys.readouterr().out
    assert "FALTA" in salida
    assert "nao encontrado" in salida
    assert "nao verificavel" in salida
    assert "0 arquivo(s)" in salida
    assert app.connection.calls == []


def test_doctor_never_starts_or_stops_anything(app):
    app.cli.print_doctor()

    assert "start" not in app.opencode.calls
    assert "stop" not in app.opencode.calls
    assert app.rotator.calls == []
    assert app.monitor.calls == []


# --- exit_app -------------------------------------------------------------


def test_exit_stops_the_monitor_and_opencode(app, capsys):
    _status(app, monitoring=True, opencode_running=True)

    app.cli.exit_app()

    assert "stop_flow" in app.orchestrator.calls
    assert "stop" in app.opencode.calls
    assert "Encerrando..." in capsys.readouterr().out


def test_exit_does_nothing_when_everything_is_already_stopped(app):
    app.cli.exit_app()

    assert "stop_flow" not in app.orchestrator.calls
    assert "stop" not in app.opencode.calls


# --- importación y arranque del script ------------------------------------


CLI_FILE = Path(cli.__file__).resolve()


def test_the_colors_are_enabled_on_a_windows_terminal(monkeypatch):
    import io
    import runpy
    import sys

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(cli.os, "name", "nt")
    monkeypatch.setenv("WT_SESSION", "1")
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=io.BytesIO()))

    espacio = runpy.run_path(str(CLI_FILE), run_name="cli_windows_ansi")

    assert espacio["USE_ANSI"]
    assert espacio["RED"] == "\033[91m"
    assert espacio["RESET"] == "\033[0m"


def test_the_colors_are_enabled_on_a_posix_tty(monkeypatch):
    import io
    import runpy
    import sys

    class Tty(io.StringIO):
        def isatty(self):
            return True

        def reconfigure(self, **kwargs):
            pass

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(cli.os, "name", "posix")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(sys, "stdout", Tty())

    espacio = runpy.run_path(str(CLI_FILE), run_name="cli_posix_ansi")

    assert espacio["USE_ANSI"] is True
    assert espacio["RED"] == "\033[91m"


def install_core_fakes(monkeypatch):
    piezas = {
        "Config": FakeConfig,
        "OpenCodeManager": FakeOpenCode,
        "ConnectionManager": FakeConnection,
        "IPRotator": FakeRotator,
        "LogMonitor": FakeMonitor,
        "Orchestrator": FakeOrchestrator,
    }
    for nombre, falso in piezas.items():
        monkeypatch.setattr(core, nombre, falso)


def run_cli_entrypoint(monkeypatch, argv, home):
    import io
    import runpy
    import sys

    salida = io.BytesIO()
    monkeypatch.setattr(
        sys, "stdout", SimpleNamespace(buffer=salida, isatty=lambda: False)
    )
    monkeypatch.setattr(sys, "argv", ["cli.py", *argv])
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))

    runpy.run_path(str(CLI_FILE), run_name="__main__")
    sys.stdout.flush()

    return salida.getvalue().decode("utf-8")


def test_the_entrypoint_runs_the_doctor(monkeypatch, tmp_path):
    install_core_fakes(monkeypatch)

    texto = run_cli_entrypoint(monkeypatch, ["pt", "--doctor"], tmp_path)

    assert "DIAGNOSTICO" in texto
    assert "Idioma        : pt" in texto


def test_the_entrypoint_says_goodbye_on_ctrl_c(monkeypatch, tmp_path):
    install_core_fakes(monkeypatch)

    def interrumpir(blocking=False):
        raise KeyboardInterrupt

    monkeypatch.setattr(keyboard, "raw_terminal", nullcontext)
    monkeypatch.setattr(keyboard, "key_available", lambda timeout=0: True)
    monkeypatch.setattr(keyboard, "read_key", interrumpir)

    texto = run_cli_entrypoint(monkeypatch, ["pt"], tmp_path)

    assert "Encerrando..." in texto


def test_the_entrypoint_falls_back_to_portuguese_without_a_language_file(monkeypatch, tmp_path):
    install_core_fakes(monkeypatch)
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path.name == ".language":
            raise OSError("sin archivo")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)

    texto = run_cli_entrypoint(monkeypatch, ["--doctor"], tmp_path)

    assert "Idioma        : pt" in texto
