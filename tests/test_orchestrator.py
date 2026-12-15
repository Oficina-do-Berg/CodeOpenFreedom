# -*- coding: utf-8 -*-
"""Checks for the small decisions inside ``core.orchestrator``.

The end-to-end flows already have the groups in ``test_orquestrador.py``; here
the target is the logic each step uses: the model fallback order, remembering
and sticking a model, the resume classification, the anti-loop counters and the
start/stop switches. Everything runs with four fakes, so nothing is started.
"""

import os

import pytest

from core.orchestrator import Orchestrator


class FakeConfig(dict):
    def set(self, key, value):
        self[key] = value


class FakeConnection:
    def __init__(self, ok=True, mensaje="ok", ip="1.2.3.4"):
        self.ok = ok
        self.mensaje = mensaje
        self.current_ip = ip
        self.proxy_url = "http://127.0.0.1:40000"
        self.llamadas = []

    def connect(self, method):
        self.llamadas.append(method)
        return self.ok, self.mensaje

    def get_status(self):
        return {"connected": True, "method": "WARP", "ip": self.current_ip, "proxy_url": self.proxy_url}


class FakeOpenCode:
    def __init__(self, free=(), usage=None, resumen=("ok", "listo")):
        self.free = list(free)
        self.usage = usage or {}
        self.resumen = resumen
        self.calls = []
        self.modelo_tui = []
        self.modelo_sesion = []
        self.tui_ok = True
        self.sesion_ok = True
        self.servicio = True
        self.tui_model_calls = 0
        self.sesion_model_calls = 0

    def list_free_models(self):
        return self.free

    def model_last_used(self):
        return self.usage

    def resume(self, proxy_url, cwd=None, model=None, session_id=None):
        self.calls.append(("resume", proxy_url, cwd, model, session_id))
        return self.resumen

    def set_tui_model(self, model):
        self.tui_model_calls += 1
        self.modelo_tui.append(model)
        return self.tui_ok

    def set_session_model(self, session_id, model):
        self.sesion_model_calls += 1
        self.modelo_sesion.append((session_id, model))
        return self.sesion_ok

    def supports_service(self):
        return self.servicio

    def restart_service(self, proxy_url=None):
        self.calls.append(("restart_service", proxy_url))
        return True

    def restart_service_calls(self):
        return [c for c in self.calls if c[0] == "restart_service"]

    def stop(self):
        self.calls.append(("stop",))

    def start(self, folder=None, proxy_url=None, continue_session=True):
        self.calls.append(("start", folder, proxy_url, continue_session))
        return True

    def is_running(self, only_dir=None):
        return False

    def is_service_running(self):
        return False

    def latest_session(self, cwd=None):
        return None, None, None

    def probe(self, proxy_url, cwd=None, model=None):
        return "ok", "pong"


class FakeRotator:
    def __init__(self, rotate=True):
        self.rotate_result = rotate
        self.llamadas = []

    def rotate(self, max_retries=1):
        self.llamadas.append(max_retries)
        return self.rotate_result


class FakeMonitor:
    def __init__(self):
        self.on_limit = None
        self.on_ask = None
        self.iniciado = 0
        self.parado = 0
        self.monitoreando = False

    def start(self):
        self.iniciado += 1
        self.monitoreando = True

    def stop(self):
        self.parado += 1
        self.monitoreando = False

    def is_monitoring(self):
        return self.monitoreando


def build(config=None, opencode=None, connection=None, rotator=None, monitor=None):
    piezas = {
        "connection_manager": connection or FakeConnection(),
        "opencode_manager": opencode or FakeOpenCode(),
        "rotator": rotator or FakeRotator(),
        "monitor": monitor or FakeMonitor(),
        "config": config if config is not None else FakeConfig(),
    }
    return Orchestrator(**piezas), piezas


class ScriptedRotator(FakeRotator):
    """Rotador con una secuencia de resultados, uno por intento."""

    def __init__(self, results):
        super().__init__()
        self.results = list(results)

    def rotate(self, max_retries=1):
        self.llamadas.append(max_retries)
        if len(self.results) > 1:
            return self.results.pop(0)
        return self.results[0]


class ScriptedOpenCode(FakeOpenCode):
    """OpenCode falso para ``_run_unlock``: probe, resume y start con guion."""

    def __init__(self, session=("ses_1", "opencode/old", None), session_error=None,
                 probes=(), resumes=(), start_ok=True, service_running=False):
        super().__init__()
        self.session = session
        self.session_error = session_error
        self.probes = list(probes)
        self.resumes = list(resumes)
        self.start_ok = start_ok
        self.service_running = service_running
        self.stopped_service = 0
        self.retry_ms = 0

    def latest_session(self, cwd=None):
        if self.session_error:
            raise self.session_error
        return self.session

    def probe(self, proxy_url, cwd=None, model=None):
        self.calls.append(("probe", model))
        return self.probes.pop(0) if self.probes else ("ok", "pong")

    def resume(self, proxy_url, cwd=None, model=None, session_id=None):
        self.calls.append(("resume", model, session_id))
        return self.resumes.pop(0) if self.resumes else ("ok", "listo")

    def retry_after_ms(self, detail):
        return self.retry_ms

    def is_service_running(self):
        return self.service_running

    def stop_service(self):
        self.stopped_service += 1
        self.calls.append(("stop_service",))

    def start(self, folder=None, proxy_url=None, continue_session=True, session_id=None):
        self.calls.append(("start", folder, proxy_url, continue_session, session_id))
        return self.start_ok


# --- orden de los modelos ------------------------------------------------


def test_candidates_start_with_the_current_and_the_last_good_model():
    opencode = FakeOpenCode(free=["opencode/a-free"], usage={})
    orch, _ = build(
        FakeConfig(
            {
                "last_good_model": "opencode/ultimo",
                "model_candidates": ["opencode/lista"],
                "max_model_switches": 10,
            }
        ),
        opencode=opencode,
    )

    assert orch._model_candidates("opencode/actual") == [
        "opencode/actual",
        "opencode/ultimo",
        "opencode/lista",
        "opencode/a-free",
    ]


def test_free_models_go_after_the_configured_ones_and_from_least_used():
    opencode = FakeOpenCode(
        free=["opencode/viejo-free", "opencode/nuevo-free"],
        usage={"opencode/viejo-free": 900, "opencode/nuevo-free": 10},
    )
    orch, _ = build(FakeConfig({"model_candidates": ["opencode/lista"]}), opencode=opencode)

    assert orch._model_candidates(None) == [
        "opencode/lista",
        "opencode/nuevo-free",
        "opencode/viejo-free",
    ]


def test_candidates_are_deduplicated():
    opencode = FakeOpenCode(free=["opencode/x-free", "opencode/x-free"])
    orch, _ = build(
        FakeConfig({"last_good_model": "opencode/x-free", "model_candidates": ["opencode/x-free"]}),
        opencode=opencode,
    )

    assert orch._model_candidates("opencode/x-free") == ["opencode/x-free"]


def test_the_candidate_list_obeys_max_model_switches():
    opencode = FakeOpenCode(free=[f"opencode/m{i}-free" for i in range(10)])
    orch, _ = build(FakeConfig({"max_model_switches": 3}), opencode=opencode)

    assert len(orch._model_candidates(None)) == 3


def test_max_model_switches_zero_still_allows_one():
    orch, _ = build(FakeConfig({"max_model_switches": 0, "model_candidates": ["opencode/a"]}))

    assert orch._model_candidates(None) == ["opencode/a"]


def test_a_broken_opencode_still_returns_the_configured_candidates():
    class Roto(FakeOpenCode):
        def list_free_models(self):
            raise RuntimeError("sin cli")

    orch, _ = build(FakeConfig({"model_candidates": ["opencode/lista"]}), opencode=Roto())

    assert orch._model_candidates(None) == ["opencode/lista"]


# --- recordar y fijar el modelo ------------------------------------------


def test_remember_model_saves_a_different_model():
    config = FakeConfig()
    orch, _ = build(config)

    orch._remember_model("opencode/bueno")

    assert config["last_good_model"] == "opencode/bueno"


def test_remember_model_ignores_the_same_model_and_none():
    config = FakeConfig({"last_good_model": "opencode/igual"})
    orch, _ = build(config)

    orch._remember_model("opencode/igual")
    orch._remember_model(None)

    assert config["last_good_model"] == "opencode/igual"


def test_remember_model_swallows_a_failing_config():
    class SinGuardar(FakeConfig):
        def set(self, key, value):
            raise OSError("disco lleno")

    orch, _ = build(SinGuardar())

    orch._remember_model("opencode/x")


def test_stick_model_updates_the_tui_and_the_session():
    opencode = FakeOpenCode()
    orch, _ = build(opencode=opencode)

    orch._stick_model("ses", "opencode/viejo", "opencode/nuevo")

    assert opencode.modelo_tui == ["opencode/nuevo"]
    assert opencode.modelo_sesion == [("ses", "opencode/nuevo")]


@pytest.mark.parametrize(
    ("session_id", "old", "new"),
    [("ses", "opencode/x", "opencode/x"), ("ses", "opencode/x", None), (None, None, "opencode/x")],
)
def test_stick_model_does_nothing_without_a_change(session_id, old, new):
    opencode = FakeOpenCode()
    orch, _ = build(opencode=opencode)

    orch._stick_model(session_id, old, new)

    assert opencode.tui_model_calls == 0
    assert opencode.sesion_model_calls == 0


def test_stick_model_survives_an_opencode_without_those_methods():
    class Minimo:
        pass

    orch, _ = build(opencode=Minimo())

    orch._stick_model("ses", "opencode/viejo", "opencode/nuevo")


# --- servicio de background ----------------------------------------------


def test_restart_service_only_runs_when_the_cli_has_one():
    opencode = FakeOpenCode()
    orch, _ = build(opencode=opencode)

    orch._restart_service()

    assert opencode.restart_service_calls() == [("restart_service", "http://127.0.0.1:40000")]


def test_restart_service_is_skipped_on_a_cli_without_service():
    opencode = FakeOpenCode()
    opencode.servicio = False
    orch, _ = build(opencode=opencode)

    orch._restart_service()

    assert opencode.restart_service_calls() == []


# --- clasificación de la retomada ----------------------------------------


@pytest.mark.parametrize(
    ("estado", "detalle", "esperado"),
    [
        ("ok", "listo", (True, "modelo opencode/m")),
        ("no_session", "", (True, "sem conversa")),
        ("auth", "", (True, "login necessário")),
        ("limit", "otra vez", (False, "otra vez")),
        ("timeout", "tarde", (False, "tarde")),
        ("raro", "algo pasó", (True, "modelo opencode/m (aviso)")),
    ],
)
def test_resume_target_classifies_every_status(estado, detalle, esperado):
    opencode = FakeOpenCode(resumen=(estado, detalle))
    orch, _ = build(opencode=opencode)

    assert orch._resume_target("/tmp", "ses", "opencode/m") == esperado


def test_a_good_resume_remembers_the_model():
    config = FakeConfig()
    orch, _ = build(config, opencode=FakeOpenCode(resumen=("ok", "")))

    orch._resume_target("/tmp", "ses", "opencode/m")

    assert config["last_good_model"] == "opencode/m"


def test_resume_target_passes_the_proxy_and_the_session():
    opencode = FakeOpenCode()
    orch, _ = build(opencode=opencode)

    orch._resume_target("/tmp/x", "ses", None)

    assert opencode.calls[0] == ("resume", "http://127.0.0.1:40000", "/tmp/x", None, "ses")


# --- rate limit y anti-loop ----------------------------------------------


def test_a_rate_limit_does_not_rotate_by_default(monkeypatch):
    orch, _ = build(FakeConfig({"rotate_on_rate_limit": False}))
    llamado = []
    monkeypatch.setattr(orch, "handle_limit_detected", lambda: llamado.append("si"))

    orch.handle_rate_limit_detected()

    assert llamado == []


def test_a_rate_limit_rotates_when_configured(monkeypatch):
    orch, _ = build(FakeConfig({"rotate_on_rate_limit": True}))
    llamado = []
    monkeypatch.setattr(orch, "handle_limit_detected", lambda: llamado.append("si"))

    orch.handle_rate_limit_detected()

    assert llamado == ["si"]


def test_the_streak_limit_pauses_the_automatic_unlock(monkeypatch):
    orch, _ = build(FakeConfig({"limit_rot_max": 2}))
    corridas = []
    monkeypatch.setattr(orch, "_run_unlock", lambda: corridas.append("unlock"))
    orch._quota_streak = 2

    orch.handle_limit_detected()

    assert corridas == []
    assert orch.last_result == "limite de desbloqueios seguidos"


def test_limit_rot_max_zero_disables_the_pause(monkeypatch):
    orch, _ = build(FakeConfig({"limit_rot_max": 0}))
    corridas = []
    monkeypatch.setattr(orch, "_run_unlock", lambda: corridas.append("unlock"))
    orch._quota_streak = 99

    orch.handle_limit_detected()

    assert corridas == ["unlock"]


def test_the_unlock_marks_is_unlocking_only_while_it_runs(monkeypatch):
    orch, _ = build()
    visto = []

    def fake_unlock():
        visto.append(orch.is_unlocking)
        visto.append(orch._handling.locked())

    monkeypatch.setattr(orch, "_run_unlock", fake_unlock)

    orch.handle_limit_detected()

    assert visto == [True, True]
    assert orch.is_unlocking is False
    assert orch._handling.locked() is False


def test_a_second_trigger_is_ignored_while_the_first_runs(monkeypatch):
    orch, _ = build()
    corridas = []
    monkeypatch.setattr(orch, "_run_unlock", lambda: corridas.append("unlock"))

    orch._handling.acquire()
    try:
        orch.handle_limit_detected()
    finally:
        orch._handling.release()

    assert corridas == []


def test_reset_streak_frees_the_automatic_unlock():
    orch, _ = build(FakeConfig({"limit_rot_max": 1}))
    orch._quota_streak = 5

    orch.reset_streak()

    assert orch._quota_streak == 0


# --- arranque y parada ---------------------------------------------------


def test_start_full_flow_connects_starts_and_monitors():
    connection = FakeConnection()
    opencode = FakeOpenCode()
    monitor = FakeMonitor()
    orch, _ = build(
        FakeConfig({"connection_method": "WARP", "auto_rotate": True}),
        opencode=opencode,
        connection=connection,
        monitor=monitor,
    )

    assert orch.start_full_flow(folder="/tmp/x") is True
    assert connection.llamadas == ["WARP"]
    assert ("start", os.path.abspath("/tmp/x"), "http://127.0.0.1:40000", True) in opencode.calls
    assert monitor.iniciado == 1


def test_a_failed_connection_stops_the_flow():
    opencode = FakeOpenCode()
    monitor = FakeMonitor()
    orch, _ = build(
        opencode=opencode, connection=FakeConnection(ok=False, mensaje="sin WARP"), monitor=monitor
    )

    assert orch.start_full_flow() is False
    assert opencode.calls == []
    assert monitor.iniciado == 0


def test_without_auto_rotate_the_monitor_is_not_started():
    monitor = FakeMonitor()
    orch, _ = build(FakeConfig({"auto_rotate": False}), monitor=monitor)

    assert orch.start_full_flow() is True
    assert monitor.iniciado == 0


def test_a_fresh_start_rotates_and_does_not_continue_the_session():
    rotator = FakeRotator()
    opencode = FakeOpenCode()
    orch, _ = build(FakeConfig({"start_continue": True}), opencode=opencode, rotator=rotator)

    orch.start_full_flow(fresh=True)

    assert rotator.llamadas == [1]
    assert ("start", orch.working_dir, "http://127.0.0.1:40000", False) in opencode.calls


def test_a_failed_rotation_does_not_block_a_fresh_start():
    orch, _ = build(rotator=FakeRotator(rotate=False))

    assert orch.start_full_flow(fresh=True) is True


def test_start_continue_false_is_honoured():
    opencode = FakeOpenCode()
    orch, _ = build(FakeConfig({"start_continue": False}), opencode=opencode)

    orch.start_full_flow()

    assert ("start", orch.working_dir, "http://127.0.0.1:40000", False) in opencode.calls


def test_start_is_refused_while_an_unlock_is_running():
    orch, _ = build()
    orch.is_unlocking = True

    assert orch.start_full_flow() is False


def test_a_failed_opencode_start_reports_false():
    class NoArranca(FakeOpenCode):
        def start(self, **kwargs):
            return False

    orch, _ = build(opencode=NoArranca())

    assert orch.start_full_flow() is False


def test_stop_flow_stops_the_monitor_and_the_tui():
    monitor = FakeMonitor()
    opencode = FakeOpenCode()
    orch, _ = build(opencode=opencode, monitor=monitor)

    orch.stop_flow()

    assert monitor.parado == 1
    assert ("stop",) in opencode.calls


# --- estado --------------------------------------------------------------


def test_get_status_publishes_every_field():
    orch, _ = build()
    orch.rotation_count = 3
    orch.model_switch_count = 2
    orch.last_result = "ok"

    assert orch.get_status() == {
        "connection": {
            "connected": True,
            "method": "WARP",
            "ip": "1.2.3.4",
            "proxy_url": "http://127.0.0.1:40000",
        },
        "opencode_running": False,
        "service_running": False,
        "monitoring": False,
        "is_unlocking": False,
        "rotation_count": 3,
        "model_switch_count": 2,
        "last_result": "ok",
    }


def test_the_constructor_wires_the_monitor_callbacks():
    monitor = FakeMonitor()
    orch, _ = build(monitor=monitor)

    assert monitor.on_limit == orch.handle_limit_detected
    assert monitor.on_ask == orch.handle_rate_limit_detected


# --- desbloqueo completo --------------------------------------------------


def test_stick_model_warns_when_the_tui_state_cannot_be_written():
    opencode = FakeOpenCode()
    opencode.tui_ok = False
    orch, _ = build(opencode=opencode)

    orch._stick_model("ses", "opencode/viejo", "opencode/nuevo")

    assert opencode.tui_model_calls == 1
    assert opencode.sesion_model_calls == 1


def test_stick_model_warns_when_the_conversation_cannot_be_pinned():
    opencode = FakeOpenCode()
    opencode.sesion_ok = False
    orch, _ = build(opencode=opencode)

    orch._stick_model("ses", "opencode/viejo", "opencode/nuevo")

    assert opencode.modelo_sesion == [("ses", "opencode/nuevo")]


def test_unlock_survives_a_broken_session_read_and_retries_the_rotation(monkeypatch):
    dormidas = []
    monkeypatch.setattr("core.orchestrator.time.sleep", dormidas.append)
    opencode = ScriptedOpenCode(
        session_error=RuntimeError("base rota"),
        service_running=True,
        probes=[("timeout", "tarde"), ("ok", "pong")],
        resumes=[("ok", "listo")],
    )
    rotator = ScriptedRotator([False, True, True])
    monitor = FakeMonitor()
    orch, _ = build(
        FakeConfig({"hunt_max": 3, "retry_delay": 4}),
        opencode=opencode,
        rotator=rotator,
        monitor=monitor,
    )

    orch._run_unlock()

    assert opencode.stopped_service == 1
    assert rotator.llamadas == [1, 1, 1]
    assert 4 in dormidas
    assert ("resume", None, None) in opencode.calls
    assert any(call[0] == "start" and call[4] is None for call in opencode.calls)
    assert orch.last_result == "desbloqueado"
    assert orch.rotation_count == 1
    assert monitor.parado == 1
    assert monitor.iniciado == 1


def test_unlock_falls_back_over_burned_and_timed_out_models(monkeypatch):
    monkeypatch.setattr("core.orchestrator.time.sleep", lambda seconds: None)
    opencode = ScriptedOpenCode(
        session=("ses_2", "opencode/old", None),
        probes=[("burned", "sin cuota"), ("burned", "otra"), ("timeout", "tarde"), ("broken", "boom")],
        resumes=[("ok", "listo")],
    )
    opencode.retry_ms = 3_600_000
    orch, _ = build(
        FakeConfig(
            {
                "hunt_max": 1,
                "retry_delay": 0,
                "probe_model": "opencode/main",
                "model_candidates": ["opencode/a", "opencode/b", "opencode/c"],
            }
        ),
        opencode=opencode,
        rotator=ScriptedRotator([True]),
    )

    orch._run_unlock()

    assert ("resume", "opencode/c", "ses_2") in opencode.calls
    assert opencode.modelo_tui == ["opencode/c"]
    assert opencode.modelo_sesion == [("ses_2", "opencode/c")]
    assert orch.model_switch_count == 1
    assert orch.last_result == "desbloqueado"


def test_unlock_reports_when_opencode_cannot_be_reopened(monkeypatch):
    monkeypatch.setattr("core.orchestrator.time.sleep", lambda seconds: None)
    opencode = ScriptedOpenCode(probes=[("ok", "pong")], resumes=[("ok", "listo")], start_ok=False)
    monitor = FakeMonitor()
    orch, _ = build(
        FakeConfig({"hunt_max": 1, "retry_delay": 0}),
        opencode=opencode,
        rotator=ScriptedRotator([True]),
        monitor=monitor,
    )

    orch._run_unlock()

    assert orch.last_result == "falha ao reabrir"
    assert orch.rotation_count == 0
    assert monitor.iniciado == 0
