# -*- coding: utf-8 -*-
"""Checks for ``core.monitor``: classification, reading and the full loop.

The monitor is what decides whether an ERROR in the OpenCode log is a real quota
limit, so the tests pin the rules from the module docstring: only ``level=error``
counts, ``noop`` beats ``rotate``, and an ERROR that is older than the start of
the monitoring is ignored.
"""

import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import core.monitor as monitor_module
from core.monitor import LogMonitor


class FakeConfig(dict):
    """Config mínima: el monitor sólo usa ``.get('settle_seconds')``."""


def build(log_path=None, **config):
    config.setdefault("settle_seconds", 0)
    return LogMonitor(FakeConfig(config), log_path=str(log_path) if log_path else None)


def line(mensaje, timestamp="2026-12-12T10:00:00", level="ERROR"):
    return f"timestamp={timestamp} level={level} msg={mensaje}"


# --- classify_line --------------------------------------------------------


def test_a_plain_info_line_is_not_a_limit():
    assert build().classify_line(line("usage limit reached", level="INFO")) is None


def test_a_line_without_level_is_ignored():
    assert build().classify_line("usage limit reached") is None


def test_empty_lines_are_ignored():
    assert build().classify_line("") is None
    assert build().classify_line(None) is None


@pytest.mark.parametrize(
    "mensaje",
    [
        "usage limit reached",
        "out of usage",
        "insufficient credits",
        "payment required",
        "ip blocked",
        "blocked ip",
        "403 forbidden by region",
        "region not allowed 403",
    ],
)
def test_rotation_patterns_are_classified_as_rotate(mensaje):
    assert build().classify_line(line(mensaje)) == "rotate"


@pytest.mark.parametrize(
    "mensaje",
    [
        "rate limit hit",
        "rate_limit_exceeded",
        "too many requests",
        "statuscode 429",
        "http 429",
    ],
)
def test_rate_limit_patterns_are_classified_as_ask(mensaje):
    assert build().classify_line(line(mensaje)) == "ask"


@pytest.mark.parametrize(
    "mensaje",
    [
        "compaction failed",
        "context length exceeded",
        "maximum context reached",
        "model not found",
        "invalid model",
        "content policy violation",
    ],
)
def test_noop_patterns_are_classified_as_noop(mensaje):
    assert build().classify_line(line(mensaje)) == "noop"


def test_noop_wins_over_rotate_in_the_same_line():
    # Rotacionar não resolve compactação, aunque la línea mencione la cuota.
    assert build().classify_line(line("compaction after usage limit")) == "noop"


def test_the_level_and_the_message_are_case_insensitive():
    texto = "timestamp=2026-12-12T10:00:00 LEVEL=Error msg=USAGE LIMIT reached"

    assert build().classify_line(texto) == "rotate"


def test_padding_between_words_does_not_hide_the_limit():
    # El log puede traer espacios de más; clasificar sin normalizar los perdía.
    texto = "timestamp=2026-12-12T10:00:00 level=ERROR msg=usage    limit   reached"

    assert build().classify_line(texto) == "rotate"
    assert build().classify_line("level=ERROR msg=http  \t 429") == "ask"


def test_an_error_older_than_the_start_is_ignored():
    monitor = build()
    monitor.start_utc = "2026-12-12T12:00:00"

    assert monitor.classify_line(line("usage limit", timestamp="2026-12-12T11:59:59")) is None


def test_an_error_from_the_start_or_later_counts():
    monitor = build()
    monitor.start_utc = "2026-12-12T12:00:00"

    assert monitor.classify_line(line("usage limit", timestamp="2026-12-12T12:00:00")) == "rotate"
    assert monitor.classify_line(line("usage limit", timestamp="2026-12-12T12:00:01")) == "rotate"


def test_a_line_without_timestamp_is_not_filtered_by_time():
    monitor = build()
    monitor.start_utc = "2026-12-12T12:00:00"

    assert monitor.classify_line("level=ERROR msg=usage limit") == "rotate"


# --- compatibilidad y primera línea ---------------------------------------


@pytest.mark.parametrize(
    ("mensaje", "esperado"),
    [("usage limit", True), ("rate limit", True), ("compaction", False), ("todo bien", False)],
)
def test_check_for_limits_still_answers_for_rotate_and_ask(mensaje, esperado):
    assert build()._check_for_limits(line(mensaje)) is esperado


def test_first_of_kind_returns_the_collapsed_line():
    texto = "\n".join(
        [
            line("todo bien", level="INFO"),
            "   " + line("usage limit    reached") + "   ",
        ]
    )

    assert build()._first_of_kind(texto, "rotate") == (
        "timestamp=2026-12-12T10:00:00 level=ERROR msg=usage limit reached"
    )


def test_first_of_kind_is_empty_when_nothing_matches():
    assert build()._first_of_kind(line("todo bien", level="INFO"), "rotate") == ""


# --- _decide --------------------------------------------------------------


def test_a_block_without_limits_decides_nothing(tmp_path):
    assert build()._decide(line("todo bien"), tmp_path / "x.log") is None


def test_a_rotate_block_is_conclusive_without_waiting(tmp_path):
    bloque = "\n".join([line("usage limit"), line("MCP reconectado", level="INFO")])

    assert build()._decide(bloque, tmp_path / "x.log") == "rotate"


def test_a_block_with_only_a_rate_limit_decides_ask(tmp_path):
    assert build()._decide(line("too many requests"), tmp_path / "x.log") == "ask"


class FakeStopEvent:
    """Reemplaza el Event del monitor y registra la espera pedida."""

    def __init__(self, parar=False):
        self.parar = parar
        self.esperas = []

    def wait(self, segundos):
        self.esperas.append(segundos)
        return self.parar

    def is_set(self):
        return self.parar

    def set(self):
        self.parar = True

    def clear(self):
        self.parar = False


def test_the_settle_wait_reads_the_file_again_before_deciding(tmp_path, monkeypatch):
    monitor = build(settle_seconds=4)
    monitor._stop_event = FakeStopEvent()
    lecturas = []

    def leer(path):
        lecturas.append(path)
        return ""

    monkeypatch.setattr(monitor, "_read_from", leer)

    assert monitor._decide(line("usage limit"), tmp_path / "x.log") == "rotate"
    assert monitor._stop_event.esperas == [4.0]
    assert lecturas == [tmp_path / "x.log"]


def test_the_settle_read_keeps_the_rotate_decided_by_the_first_block(tmp_path, monkeypatch):
    monitor = build(settle_seconds=4)
    monitor._stop_event = FakeStopEvent()
    lecturas = []

    def leer(path):
        lecturas.append(path)
        return "\n".join([line("mcp connected", level="INFO"), line("usage limit again")])

    monkeypatch.setattr(monitor, "_read_from", leer)

    assert monitor._decide(line("usage limit"), tmp_path / "x.log") == "rotate"
    assert len(lecturas) == 1


def test_without_settle_the_block_is_decided_at_once(tmp_path, monkeypatch):
    monitor = build(settle_seconds=0)
    monitor._stop_event = FakeStopEvent()
    monkeypatch.setattr(monitor, "_read_from", lambda path: pytest.fail("no debe releer"))

    assert monitor._decide(line("usage limit"), tmp_path / "x.log") == "rotate"
    assert monitor._stop_event.esperas == []


def test_a_rate_limit_alone_does_not_wait(tmp_path, monkeypatch):
    monitor = build(settle_seconds=4)
    monitor._stop_event = FakeStopEvent()
    monkeypatch.setattr(monitor, "_read_from", lambda path: pytest.fail("no debe releer"))

    assert monitor._decide(line("too many requests"), tmp_path / "x.log") == "ask"
    assert monitor._stop_event.esperas == []


def test_a_stop_during_the_settle_wait_decides_nothing(tmp_path):
    monitor = build(settle_seconds=4)
    monitor._stop_event = FakeStopEvent(parar=True)

    assert monitor._decide(line("usage limit"), tmp_path / "x.log") is None


# --- lectura de archivos --------------------------------------------------


def test_read_from_only_returns_what_is_new(tmp_path):
    ruta = tmp_path / "x.log"
    ruta.write_text("viejo\n", encoding="utf-8")
    monitor = build(ruta)
    # start() toma el tamaño de los logs existentes y _prime arranca desde ahí.
    monitor._base_sizes = monitor._snapshot_sizes()
    monitor._prime(ruta)

    with ruta.open("a", encoding="utf-8") as handle:
        handle.write("nuevo\n")

    assert monitor._read_from(ruta) == "nuevo\n"
    assert monitor._read_from(ruta) == ""


def test_read_from_a_missing_file_returns_nothing(tmp_path):
    monitor = build()

    assert monitor._read_from(tmp_path / "no-existe.log") == ""


def test_prime_starts_at_the_size_the_log_had(tmp_path):
    ruta = tmp_path / "x.log"
    ruta.write_text("ya escrito\n", encoding="utf-8")
    monitor = build(ruta)
    monitor._base_sizes = {str(ruta): ruta.stat().st_size}

    monitor._prime(ruta)

    assert monitor._current_file == ruta
    assert monitor.last_position == ruta.stat().st_size


def test_snapshot_sizes_records_the_existing_log(tmp_path):
    ruta = tmp_path / "x.log"
    ruta.write_text("12345", encoding="utf-8")

    assert build(ruta)._snapshot_sizes() == {str(ruta): 5}


def test_snapshot_sizes_of_a_missing_log_is_empty(tmp_path):
    assert build(tmp_path / "no-existe.log")._snapshot_sizes() == {}


def test_the_latest_log_is_the_newest_one(tmp_path, monkeypatch):
    viejo = tmp_path / "viejo.log"
    nuevo = tmp_path / "nuevo.log"
    viejo.write_text("a", encoding="utf-8")
    nuevo.write_text("b", encoding="utf-8")
    os.utime(viejo, (1000, 1000))
    os.utime(nuevo, (2000, 2000))
    monitor = build()
    monkeypatch.setattr(monitor, "_log_dir", lambda: tmp_path)

    assert monitor._get_latest_log() == nuevo


def test_the_latest_log_is_none_when_the_folder_does_not_exist(tmp_path, monkeypatch):
    monitor = build()
    monkeypatch.setattr(monitor, "_log_dir", lambda: tmp_path / "no-existe")

    assert monitor._get_latest_log() is None


def test_the_log_folder_is_the_opencode_one_under_home():
    assert build()._log_dir() == Path.home() / ".local" / "share" / "opencode" / "log"


class BrokenEntry:
    """Entrada del directorio que no se deja inspeccionar."""

    def __init__(self):
        self.stat_called = False

    def is_file(self):
        raise OSError("permiso denegado")

    def stat(self):
        self.stat_called = True
        raise OSError("permiso denegado")


def test_a_folder_entry_that_cannot_be_read_is_skipped(monkeypatch):
    roto = BrokenEntry()
    carpeta = SimpleNamespace(exists=lambda: True, glob=lambda pattern: [roto])
    monitor = build()
    monkeypatch.setattr(monitor, "_log_dir", lambda: carpeta)

    assert monitor._get_latest_log() is None
    assert roto.stat_called is False


class BrokenLogPath:
    """``log_path`` que existe pero no deja leer su tamaño."""

    def exists(self):
        return True

    def stat(self):
        raise OSError("permiso denegado")

    def __str__(self):
        return "x.log"


def test_snapshot_sizes_survives_a_log_that_cannot_be_measured(tmp_path):
    monitor = build()
    monitor.log_path = BrokenLogPath()

    assert monitor._snapshot_sizes() == {}


def test_snapshot_sizes_scans_the_log_folder_and_skips_broken_entries(tmp_path):
    uno = tmp_path / "a.log"
    dos = tmp_path / "b.log"
    uno.write_text("123", encoding="utf-8")
    dos.write_text("12345", encoding="utf-8")
    roto = BrokenEntry()
    carpeta = SimpleNamespace(exists=lambda: True, glob=lambda pattern: [uno, roto, dos])
    monitor = build()
    monitor._log_dir = lambda: carpeta

    assert monitor._snapshot_sizes() == {str(uno): 3, str(dos): 5}


def test_snapshot_sizes_of_a_missing_log_folder_is_empty(monkeypatch):
    carpeta = SimpleNamespace(exists=lambda: False, glob=lambda pattern: pytest.fail("no debe listar"))
    monitor = build()
    monitor._log_dir = lambda: carpeta

    assert monitor._snapshot_sizes() == {}


# --- arranque, parada y loop ---------------------------------------------


def test_spawn_without_a_callback_starts_no_thread(monkeypatch):
    monkeypatch.setattr(
        monitor_module.threading,
        "Thread",
        lambda *args, **kwargs: pytest.fail("no debe arrancar un hilo"),
    )

    build()._spawn(None)


def run_one_iteration(monitor):
    """Ejecuta el loop una sola vez con un Event que corta al primer wait."""
    monitor.monitoring = True
    monitor._stop_event = FakeStopEvent(parar=True)
    monitor._monitor_loop(monitor._generation)


def test_the_loop_waits_when_there_is_no_log(tmp_path):
    monitor = build(tmp_path / "no-existe.log")

    run_one_iteration(monitor)

    assert monitor._stop_event.esperas == [2]
    assert monitor.monitoring is False


class BrokenPath:
    """Path cuyo stat falla, como un log borrado a mitad de lectura."""

    def stat(self):
        raise OSError("desaparecio")

    def __str__(self):
        return "x.log"


def test_the_loop_survives_a_log_that_disappears_between_checks(monkeypatch):
    monitor = build()
    monitor.monitoring = True
    monitor._stop_event = FakeStopEvent(parar=True)
    monkeypatch.setattr(monitor, "_get_latest_log", lambda: BrokenPath())

    monitor._monitor_loop(monitor._generation)

    assert monitor._stop_event.esperas == [1]
    assert monitor.monitoring is False


class ScriptedStopEvent(FakeStopEvent):
    """Event que responde una secuencia y después siempre corta."""

    def __init__(self, respuestas):
        super().__init__()
        self.respuestas = list(respuestas)

    def wait(self, segundos):
        self.esperas.append(segundos)
        return self.respuestas.pop(0) if self.respuestas else True


def test_the_loop_keeps_waiting_while_there_is_no_log(monkeypatch):
    monitor = build()
    monitor.monitoring = True
    monitor._stop_event = ScriptedStopEvent([False])
    monkeypatch.setattr(monitor, "_get_latest_log", lambda: None)

    monitor._monitor_loop(monitor._generation)

    assert monitor._stop_event.esperas == [2, 2]
    assert monitor.monitoring is False


def test_the_loop_tries_again_after_a_failed_stat(tmp_path, monkeypatch):
    ruta = tmp_path / "opencode.log"
    ruta.write_text("", encoding="utf-8")
    rutas = iter([BrokenPath(), ruta])
    monitor = build()
    monitor.monitoring = True
    monitor._stop_event = ScriptedStopEvent([False])
    monkeypatch.setattr(monitor, "_get_latest_log", lambda: next(rutas))

    monitor._monitor_loop(monitor._generation)

    assert monitor._stop_event.esperas == [1, 1]
    assert monitor._current_file == ruta


def test_the_loop_starts_again_from_zero_when_the_log_shrinks(tmp_path):
    ruta = tmp_path / "opencode.log"
    ruta.write_text("abc", encoding="utf-8")
    monitor = build(ruta)
    monitor._base_sizes = {str(ruta): 100}

    run_one_iteration(monitor)

    assert monitor.last_position == 3


def test_the_loop_spawns_the_limit_callback_and_stops(tmp_path, monkeypatch):
    ruta = tmp_path / "opencode.log"
    ruta.write_text(line("usage limit reached") + "\n", encoding="utf-8")
    monitor = build(ruta)
    monitor._base_sizes = {str(ruta): 0}
    disparos = []
    monitor.on_limit = lambda: disparos.append("rotate")
    monkeypatch.setattr(monitor, "_spawn", lambda callback: disparos.append(callback))

    run_one_iteration(monitor)

    assert disparos == [monitor.on_limit]
    assert monitor.monitoring is False
    assert monitor._last_trigger > 0


def test_the_loop_reports_a_rate_limit_without_stopping(tmp_path, monkeypatch):
    ruta = tmp_path / "opencode.log"
    ruta.write_text(line("too many requests") + "\n", encoding="utf-8")
    monitor = build(ruta)
    monitor._base_sizes = {str(ruta): 0}
    avisos = []
    monitor.on_ask = lambda: avisos.append("ask")
    monkeypatch.setattr(monitor, "_spawn", lambda callback: avisos.append(callback))

    run_one_iteration(monitor)

    # El rate limit se avisa, pero no corta el monitoreo por sí solo: lo corta
    # el stop_event al final de la iteración.
    assert avisos == [monitor.on_ask]
    assert monitor._stop_event.esperas == [1]


def test_start_replaces_a_previous_loop(tmp_path):
    ruta = tmp_path / "opencode.log"
    ruta.write_text("", encoding="utf-8")
    monitor = build(ruta)
    viejo = threading.Thread(target=monitor._stop_event.wait, daemon=True)
    viejo.start()
    monitor.monitor_thread = viejo
    monitor.monitoring = True

    monitor.start()
    try:
        assert viejo.is_alive() is False
        assert monitor.monitor_thread is not viejo
        assert monitor.monitoring is True
        assert monitor.is_monitoring() is True
    finally:
        monitor.stop()


def test_stop_before_starting_does_nothing():
    monitor = build()

    monitor.stop()

    assert monitor._generation == 0
    assert monitor.monitor_thread is None
    assert monitor._stop_event.is_set() is False


# --- ciclo completo -------------------------------------------------------


def test_is_monitoring_is_false_before_starting():
    assert build().is_monitoring() is False


def test_the_loop_triggers_the_callback_on_a_confirmed_limit(tmp_path):
    ruta = tmp_path / "opencode.log"
    ruta.write_text("", encoding="utf-8")
    disparos = []
    monitor = LogMonitor(FakeConfig({"settle_seconds": 0}), log_path=str(ruta))
    monitor.on_limit = lambda: disparos.append("rotate")
    monitor.monitoring = True
    hilo = threading.Thread(target=monitor._monitor_loop, args=(monitor._generation,), daemon=True)
    hilo.start()

    try:
        with ruta.open("a", encoding="utf-8") as handle:
            handle.write(line("usage limit reached") + "\n")

        limite = time.time() + 8
        while time.time() < limite and not disparos:
            time.sleep(0.1)
    finally:
        monitor.monitoring = False
        monitor._stop_event.set()
        hilo.join(timeout=5)

    assert disparos == ["rotate"]
    assert monitor.monitoring is False
