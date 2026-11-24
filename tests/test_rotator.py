# -*- coding: utf-8 -*-
"""Checks for ``core.rotator.IPRotator`` with recording doubles.

The rotator drives a connection manager and, optionally, the OpenCode manager.
Both are replaced here by fakes, and ``time.sleep`` is patched out so the retry
loop runs instantly and nothing real (WARP, TUI, database) is touched.
"""

import pytest

import core.rotator as rotator_module
from core.rotator import IPRotator


class FakeConfig:
    """Only ``get`` is used by the rotator."""

    def __init__(self, **values):
        self.values = {
            "connection_method": "WARP",
            "max_retries": 3,
            "retry_delay": 5,
            **values,
        }

    def get(self, key, default=None):
        return self.values.get(key, default)


class FakeConnection:
    def __init__(self, results=None, method="WARP"):
        self.current_method = method
        self.results = list(results or [])
        self.calls = []

    def rotate_warp_ip(self, max_attempts=1):
        self.calls.append(max_attempts)
        if not self.results:
            return False, "sem resultado"
        # A última resposta se repete, então um limite de tentativas maior que a
        # lista continua recebendo um resultado em vez de estourar.
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


class FakeOpenCode:
    def __init__(self, deep_reset_result=True):
        self.opencode_path = None
        self.find_calls = 0
        self.deep_reset_calls = 0
        self.deep_reset_result = deep_reset_result

    def find_opencode(self):
        self.find_calls += 1
        self.opencode_path = "C:/opencode/opencode.exe"

    def deep_reset(self):
        self.deep_reset_calls += 1
        return self.deep_reset_result


@pytest.fixture(autouse=True)
def slept(monkeypatch):
    """Replace ``time.sleep`` and report the requested delays."""
    delays = []
    monkeypatch.setattr(rotator_module.time, "sleep", delays.append)
    return delays


@pytest.mark.parametrize(
    "message",
    [
        "Usage limit reached",
        "OUT OF USAGE",
        "insufficient credits",
        "Payment Required",
        "rate limit exceeded",
        "Too Many Requests",
        "HTTP 429",
    ],
)
def test_limit_errors_trigger_a_rotation(message):
    rotator = IPRotator(FakeConnection(), FakeConfig())

    assert rotator.should_rotate(message) is True


@pytest.mark.parametrize("message", ["conexão caiu", "timeout", "model not found", ""])
def test_other_errors_do_not_trigger_a_rotation(message):
    rotator = IPRotator(FakeConnection(), FakeConfig())

    assert rotator.should_rotate(message) is False


def test_successful_rotation_stops_after_the_first_attempt(slept):
    connection = FakeConnection([(True, "novo ip")])
    rotator = IPRotator(connection, FakeConfig())

    assert rotator.rotate() is True
    assert connection.calls == [1]
    assert rotator.rotation_count == 1
    assert slept == []


def test_failed_attempts_keep_going_until_the_limit(slept):
    connection = FakeConnection([(False, "warp fora")])
    rotator = IPRotator(connection, FakeConfig(max_retries=3, retry_delay=7))

    assert rotator.rotate() is False
    assert connection.calls == [1, 1, 1]
    assert slept == [7, 7]
    assert rotator.rotation_count == 0


def test_the_last_attempt_gives_up_without_waiting_again(slept):
    connection = FakeConnection([(False, "warp fora")])
    rotator = IPRotator(connection, FakeConfig(max_retries=1))

    assert rotator.rotate() is False
    assert connection.calls == [1]
    assert slept == []


def test_max_retries_argument_overrides_the_config(slept):
    connection = FakeConnection([(False, "warp fora")])
    rotator = IPRotator(connection, FakeConfig(max_retries=5))

    assert rotator.rotate(max_retries=2) is False
    assert len(connection.calls) == 2


def test_zero_retries_still_tries_once(slept):
    connection = FakeConnection([(True, "ok")])
    rotator = IPRotator(connection, FakeConfig(max_retries=0))

    assert rotator.rotate() is True
    assert connection.calls == [1]


def test_rotation_count_accumulates(slept):
    rotator = IPRotator(FakeConnection([(True, "ok")]), FakeConfig())

    rotator.rotate()
    rotator.rotate()

    assert rotator.rotation_count == 2


def test_unsupported_method_returns_false_without_rotating(slept):
    connection = FakeConnection([(True, "ok")], method="Direct")
    rotator = IPRotator(connection, FakeConfig(connection_method="Direct"))

    assert rotator.rotate() is False
    assert connection.calls == []
    assert connection.current_method == "Direct"


def test_method_already_set_on_the_connection_wins_over_the_config(slept):
    connection = FakeConnection([(True, "ok")], method="WARP")
    rotator = IPRotator(connection, FakeConfig(connection_method="Direct"))

    assert rotator.rotate() is True
    assert connection.calls == [1]


def test_deep_reset_searches_for_the_binary_and_runs_first(slept):
    opencode = FakeOpenCode()
    rotator = IPRotator(FakeConnection([(True, "ok")]), FakeConfig(), opencode)

    assert rotator.rotate(deep_reset=True) is True
    assert opencode.find_calls == 1
    assert opencode.deep_reset_calls == 1


def test_deep_reset_skips_the_search_when_the_binary_is_known(slept):
    opencode = FakeOpenCode()
    opencode.opencode_path = "C:/opencode/opencode.exe"
    rotator = IPRotator(FakeConnection([(True, "ok")]), FakeConfig(), opencode)

    rotator.rotate(deep_reset=True)

    assert opencode.find_calls == 0
    assert opencode.deep_reset_calls == 1


def test_deep_reset_with_warnings_does_not_cancel_the_rotation(slept):
    opencode = FakeOpenCode(deep_reset_result=False)
    connection = FakeConnection([(True, "ok")])
    rotator = IPRotator(connection, FakeConfig(), opencode)

    assert rotator.rotate(deep_reset=True) is True
    assert connection.calls == [1]


def test_deep_reset_is_ignored_without_an_opencode_manager(slept):
    rotator = IPRotator(FakeConnection([(True, "ok")]), FakeConfig(), None)

    assert rotator.rotate(deep_reset=True) is True


def test_enable_and_disable_only_flip_the_switch():
    rotator = IPRotator(FakeConnection(), FakeConfig())

    assert rotator.enabled is False
    rotator.enable()
    assert rotator.enabled is True
    rotator.disable()
    assert rotator.enabled is False
