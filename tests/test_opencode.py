# -*- coding: utf-8 -*-
"""Checks for ``core.opencode``.

Nothing here starts the CLI or reads the real ``~/.local/share/opencode``: the
database cases build a tiny ``opencode.db`` in ``tmp_path`` and the CLI cases
stub ``_run_cli``. ``psutil`` is only used through small fake processes.
"""

import json
import sqlite3
import subprocess
from pathlib import Path

import psutil
import pytest

from core.opencode import OpenCodeManager


class FakeConfig(dict):
    """Config mínima: el manager usa ``.get``."""


class FakeProc:
    """Proceso falso: sólo lo que miran _cmdline_parts y _same_dir."""

    def __init__(self, info=None, cwd=None, error=None, pid=1234):
        self.info = info or {}
        self.pid = pid
        self._cwd = cwd
        self._error = error

    def cwd(self):
        if self._error:
            raise self._error
        return self._cwd


def build(**config):
    return OpenCodeManager(FakeConfig(config))


def cli_result(stdout="", stderr="", returncode=0):
    return subprocess.CompletedProcess(["opencode"], returncode, stdout, stderr)


# --- shim del launcher ----------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [
        r"C:\Users\Admin\opencode-infinite\bin\opencode.cmd",
        "C:/Users/Admin/opencode-infinite/bin/opencode.bat",
    ],
)
def test_the_launcher_shim_is_recognised(ruta):
    assert OpenCodeManager._is_launcher_shim(ruta) is True


@pytest.mark.parametrize(
    "ruta",
    [
        r"C:\Users\Admin\AppData\Roaming\npm\opencode.cmd",
        r"C:\Users\Admin\opencode-infinite\bin\opencode.exe",
        "/usr/local/bin/opencode",
    ],
)
def test_a_real_install_is_not_a_shim(ruta):
    assert OpenCodeManager._is_launcher_shim(ruta) is False


def test_resolve_shim_finds_the_exe_next_to_the_cmd(tmp_path):
    bin_dir = tmp_path / "node_modules" / "@opencode" / "cli" / "bin"
    bin_dir.mkdir(parents=True)
    exe = bin_dir / "opencode.exe"
    exe.write_text("", encoding="utf-8")
    cmd = tmp_path / "opencode.cmd"
    cmd.write_text("", encoding="utf-8")

    assert OpenCodeManager._resolve_shim(str(cmd)) == str(exe)


def test_resolve_shim_keeps_the_path_when_there_is_no_exe(tmp_path):
    cmd = tmp_path / "opencode.cmd"
    cmd.write_text("", encoding="utf-8")

    assert OpenCodeManager._resolve_shim(str(cmd)) == str(cmd)


def test_resolve_shim_ignores_a_plain_binary(tmp_path):
    exe = tmp_path / "opencode"
    exe.write_text("", encoding="utf-8")

    assert OpenCodeManager._resolve_shim(str(exe)) == str(exe)


# --- entorno del proceso --------------------------------------------------


def test_the_proxy_is_exported_to_every_variable(monkeypatch):
    env = build()._build_env("http://127.0.0.1:40000")

    for clave in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        assert env[clave] == "http://127.0.0.1:40000"
    assert env["NO_PROXY"] == "localhost,127.0.0.1,::1"
    assert env["no_proxy"] == "localhost,127.0.0.1,::1"


def test_without_a_proxy_the_variables_are_removed(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://viejo:1")
    monkeypatch.setenv("https_proxy", "http://viejo:1")

    env = build()._build_env(None)

    assert "HTTP_PROXY" not in env
    assert "https_proxy" not in env


def test_the_env_keeps_the_rest_of_the_system_environment(monkeypatch):
    # En Windows os.environ normaliza las claves a mayúsculas.
    monkeypatch.setenv("OPencode_PRUEBA", "1")

    assert build()._build_env(None)["OPENCODE_PRUEBA"] == "1"


# --- línea de comandos ----------------------------------------------------


def test_the_subcommand_skips_the_binary_and_the_script():
    assert OpenCodeManager._subcommand(["C:\\x\\opencode.exe", "run", "--auto"]) == "run"
    assert OpenCodeManager._subcommand(["node", "opencode.js", "serve", "--port", "1"]) == "serve"
    assert OpenCodeManager._subcommand(["/usr/bin/opencode", "auth", "login"]) == "auth"


def test_the_subcommand_skips_flags():
    assert OpenCodeManager._subcommand(["opencode", "--help"]) == ""
    assert OpenCodeManager._subcommand(["opencode"]) == ""


def test_the_subcommand_accepts_a_plain_string():
    assert OpenCodeManager._subcommand("opencode models") == "models"


def test_the_tui_is_the_default_and_the_subcommands_are_not():
    assert build()._is_tui_cmdline(["opencode"]) is True
    assert build()._is_tui_cmdline(["opencode", "--model", "x"]) is True
    assert build()._is_tui_cmdline(["opencode", "serve", "--service"]) is False
    assert build()._is_tui_cmdline(["opencode", "auth", "login"]) is False


def test_cmdline_parts_survives_a_process_without_cmdline():
    assert OpenCodeManager._cmdline_parts(FakeProc()) == []


def test_same_dir_compares_the_absolute_path(tmp_path):
    proc = FakeProc(cwd=str(tmp_path))

    assert OpenCodeManager._same_dir(proc, str(tmp_path)) is True


def test_same_dir_is_false_for_another_folder(tmp_path):
    proc = FakeProc(cwd=str(tmp_path / "otro"))

    assert OpenCodeManager._same_dir(proc, str(tmp_path)) is False


def test_same_dir_is_false_when_the_process_cannot_be_read(tmp_path):
    proc = FakeProc(error=psutil.AccessDenied())

    assert OpenCodeManager._same_dir(proc, str(tmp_path)) is False


# --- modelo / sesiones (sqlite de verdad, en tmp_path) --------------------


def make_db(tmp_path, filas=()):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir(exist_ok=True)
    db = carpeta / "opencode.db"
    con = sqlite3.connect(db)
    con.execute(
        "create table session_v2 (id text primary key, parent_id text, model text, "
        "directory text, time_archived integer, time_updated integer)"
    )
    con.executemany(
        "insert into session_v2 (id, parent_id, model, directory, time_archived, time_updated) "
        "values (?, ?, ?, ?, ?, ?)",
        filas,
    )
    con.commit()
    con.close()
    return carpeta, db


def manager_with_db(tmp_path, filas=()):
    carpeta, db = make_db(tmp_path, filas)
    manager = build()
    manager.get_data_folder = lambda: carpeta
    return manager, db


MODELO = json.dumps({"providerID": "opencode", "id": "iceman-free"})


@pytest.mark.parametrize(
    ("raw", "esperado"),
    [
        (MODELO, "opencode/iceman-free"),
        ({"providerID": "p", "id": "m"}, "p/m"),
        (None, None),
        ("", None),
        ("no-json", None),
        (json.dumps({"providerID": "p"}), None),
        (json.dumps({"id": "m"}), None),
    ],
)
def test_model_ref_makes_provider_slash_model(raw, esperado):
    assert OpenCodeManager._model_ref(raw) == esperado


def test_latest_session_takes_the_most_recent_of_the_folder(tmp_path):
    manager, _ = manager_with_db(
        tmp_path,
        [
            ("s1", None, MODELO, str(tmp_path), 0, 100),
            ("s2", None, MODELO, str(tmp_path), 0, 300),
        ],
    )

    session_id, modelo, carpeta = manager.latest_session(cwd=str(tmp_path))

    assert (session_id, modelo, carpeta) == ("s2", "opencode/iceman-free", str(tmp_path))


def test_latest_session_skips_archived_and_child_sessions(tmp_path):
    manager, _ = manager_with_db(
        tmp_path,
        [
            ("archivada", None, MODELO, str(tmp_path), 1, 900),
            ("hija", "padre", MODELO, str(tmp_path), 0, 800),
            ("buena", None, MODELO, str(tmp_path), 0, 100),
        ],
    )

    assert manager.latest_session(cwd=str(tmp_path))[0] == "buena"


def test_latest_session_of_another_folder_is_ignored(tmp_path):
    manager, _ = manager_with_db(
        tmp_path, [("ajena", None, MODELO, str(tmp_path / "otro"), 0, 100)]
    )

    assert manager.latest_session(cwd=str(tmp_path)) == (None, None, None)


def test_latest_session_without_a_database_is_silent(tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path / "no-existe"

    assert manager.latest_session() == (None, None, None)


def test_model_last_used_keeps_the_newest_per_model(tmp_path):
    manager, _ = manager_with_db(
        tmp_path,
        [
            ("s1", None, MODELO, str(tmp_path), 0, 100),
            ("s2", None, MODELO, str(tmp_path), 0, 500),
            ("s3", None, json.dumps({"providerID": "p", "id": "otro"}), str(tmp_path), 0, 300),
        ],
    )

    assert manager.model_last_used() == {"opencode/iceman-free": 500, "p/otro": 300}


def test_set_session_model_writes_the_model_and_its_variant(tmp_path):
    manager, db = manager_with_db(tmp_path, [("ses", None, MODELO, str(tmp_path), 0, 1)])
    estado = tmp_path / "model.json"
    estado.write_text(json.dumps({"variant": {"p/nuevo": "max"}}), encoding="utf-8")
    manager.get_tui_model_state_path = lambda: estado

    assert manager.set_session_model("ses", "p/nuevo") is True

    con = sqlite3.connect(db)
    guardado = json.loads(con.execute("select model from session_v2 where id='ses'").fetchone()[0])
    con.close()
    assert guardado == {"providerID": "p", "id": "nuevo", "variant": "max"}


@pytest.mark.parametrize(
    ("session_id", "modelo"),
    [(None, "p/m"), ("ses", None), ("ses", "sin-barra"), ("", "p/m")],
)
def test_set_session_model_rejects_incomplete_arguments(tmp_path, session_id, modelo):
    manager, _ = manager_with_db(tmp_path, [("ses", None, MODELO, str(tmp_path), 0, 1)])

    assert manager.set_session_model(session_id, modelo) is False


def test_set_session_model_of_a_missing_session_does_nothing(tmp_path):
    manager, _ = manager_with_db(tmp_path, [])

    assert manager.set_session_model("no-existe", "p/m") is False


# --- credenciales ---------------------------------------------------------


def test_credential_count_without_a_database_is_none(tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path / "no-existe"

    assert manager.get_credential_count() is None


def test_credential_count_reads_the_table(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    con = sqlite3.connect(carpeta / "opencode.db")
    con.execute("create table credential (id text)")
    con.executemany("insert into credential values (?)", [("a",), ("b",)])
    con.commit()
    con.close()
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.get_credential_count() == 2


def test_credential_count_of_an_empty_database_is_zero(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    con = sqlite3.connect(carpeta / "opencode.db")
    con.execute("create table credential (id text)")
    con.commit()
    con.close()
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.get_credential_count() == 0


def test_credential_count_of_a_broken_database_is_none(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    (carpeta / "opencode.db").write_bytes(b"no es sqlite")
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.get_credential_count() is None


# --- estado del TUI ------------------------------------------------------


def test_the_tui_state_reads_a_missing_file_as_empty(tmp_path):
    manager = build()
    manager.get_tui_model_state_path = lambda: tmp_path / "model.json"

    assert manager._read_tui_model_state() == {}


def test_the_tui_state_ignores_broken_json(tmp_path):
    estado = tmp_path / "model.json"
    estado.write_text("{", encoding="utf-8")
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager._read_tui_model_state() == {}


def test_the_tui_state_ignores_a_json_array(tmp_path):
    estado = tmp_path / "model.json"
    estado.write_text("[1, 2]", encoding="utf-8")
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager._read_tui_model_state() == {}


def test_writing_and_reading_the_tui_state_round_trips(tmp_path):
    estado = tmp_path / "sub" / "model.json"
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager._write_tui_model_state({"recents": ["p/m"]}) is True
    assert manager._read_tui_model_state() == {"recents": ["p/m"]}
    assert not (tmp_path / "sub" / "model.json.tmp").exists()


def test_variant_for_returns_the_mapped_value(tmp_path):
    estado = tmp_path / "model.json"
    estado.write_text(json.dumps({"variant": {"p/m": "max"}}), encoding="utf-8")
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager._tui_variant_for("p/m") == "max"
    assert manager._tui_variant_for("p/otro") == ""


def test_variant_for_without_state_is_empty(tmp_path):
    manager = build()
    manager.get_tui_model_state_path = lambda: tmp_path / "nada.json"

    assert manager._tui_variant_for("p/m") == ""


# --- eventos y límites ---------------------------------------------------


def test_json_events_skip_anything_that_is_not_a_json_object():
    salida = "\n".join(
        [
            '{"type": "text"}',
            "texto suelto",
            "",
            "[1, 2]",
            "{roto",
            '{"type": "error"}',
        ]
    )

    assert [e["type"] for e in OpenCodeManager._json_events(salida)] == ["text", "error"]


def test_json_events_of_nothing_is_an_empty_list():
    assert OpenCodeManager._json_events("") == []
    assert OpenCodeManager._json_events(None) == []


def test_the_first_error_event_is_returned():
    eventos = [
        {"type": "text"},
        {"type": "error", "error": {"type": "FreeUsageLimitError", "message": "quota"}},
        {"type": "error", "error": {"type": "Otro", "message": "x"}},
    ]

    assert OpenCodeManager._event_error(eventos) == ("FreeUsageLimitError", "quota")


def test_without_an_error_event_the_tuple_is_empty():
    assert OpenCodeManager._event_error([{"type": "text"}]) == ("", "")
    assert OpenCodeManager._event_error([]) == ("", "")


@pytest.mark.parametrize(
    ("tipo", "mensaje", "esperado"),
    [
        ("FreeUsageLimitError", "", True),
        ("free-limit", "", True),
        ("", "free usage limit", True),
        ("", "quota exceeded", True),
        ("", "usage limit reached", True),
        ("RateLimitError", "rate limit", False),
        ("", "todo bien", False),
    ],
)
def test_event_is_limit_looks_at_type_and_message(tipo, mensaje, esperado):
    assert OpenCodeManager._event_is_limit(tipo, mensaje) is esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("free usage limit", True),
        ("out of usage", True),
        ("insufficient credits", True),
        ("ip is blocked", True),
        ("not available in your country", True),
        ("403 from region", True),
        ("rate limit", False),
        ("too many requests", False),
        ("", False),
    ],
)
def test_looks_limited_only_accepts_quota_and_region(texto, esperado):
    assert OpenCodeManager._looks_limited(texto) is esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ('{"retryAfterMs": 45000}', 45000),
        ('{"retryAfterMs" : 7 }', 7),
        ('{"retryAfter": 9}', 0),
        ("", 0),
        (None, 0),
    ],
)
def test_retry_after_ms_reads_the_field(texto, esperado):
    assert OpenCodeManager.retry_after_ms(texto) == esperado


# --- capacidades del CLI -------------------------------------------------


def test_supports_standalone_reads_the_help_once(monkeypatch):
    manager = build()
    llamadas = []

    def fake_run(args, **kwargs):
        llamadas.append(args)
        return cli_result(stdout="uso: opencode [--standalone] ...")

    monkeypatch.setattr(manager, "_run_cli", fake_run)

    assert manager.supports_standalone() is True
    assert manager.supports_standalone() is True
    assert llamadas == [["--help"]]


def test_supports_standalone_is_false_without_the_flag(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "_run_cli", lambda args, **kwargs: cli_result(stdout="uso: opencode"))

    assert manager.supports_standalone() is False


def test_supports_service_needs_a_successful_help_with_status(monkeypatch):
    manager = build()
    monkeypatch.setattr(
        manager,
        "_run_cli",
        lambda args, **kwargs: cli_result(stdout="comandos: start status stop"),
    )

    assert manager.supports_service() is True


def test_supports_service_is_false_when_the_subcommand_fails(monkeypatch):
    manager = build()
    monkeypatch.setattr(
        manager,
        "_run_cli",
        lambda args, **kwargs: cli_result(stdout="status", returncode=1),
    )

    assert manager.supports_service() is False


def test_supports_archived_reads_the_run_help(monkeypatch):
    manager = build()
    monkeypatch.setattr(
        manager, "_run_cli", lambda args, **kwargs: cli_result(stdout="opciones: --archived --auto")
    )

    assert manager.supports_archived() is True


# --- modelos gratuitos ---------------------------------------------------


def test_free_models_keep_only_the_opencode_free_ones(monkeypatch):
    manager = build()
    salida = "\n".join(
        [
            "  opencode/iceman-free  ",
            "opencode/deepseek-free",
            "anthropic/claude-free",
            "opencode/otro-modelo",
            "basura",
        ]
    )

    def fake_run(args, **kwargs):
        if args == ["--help"]:
            return cli_result(stdout="")
        return cli_result(stdout=salida)

    monkeypatch.setattr(manager, "_run_cli", fake_run)

    assert manager.list_free_models() == ["opencode/iceman-free", "opencode/deepseek-free"]


def test_free_models_are_cached(monkeypatch):
    manager = build()
    llamadas = []

    def fake_run(args, **kwargs):
        llamadas.append(list(args))
        if args == ["--help"]:
            return cli_result(stdout="")
        return cli_result(stdout="opencode/x-free")

    monkeypatch.setattr(manager, "_run_cli", fake_run)

    assert manager.list_free_models() == ["opencode/x-free"]
    despues_de_la_primera = len(llamadas)

    assert manager.list_free_models() == ["opencode/x-free"]
    assert len(llamadas) == despues_de_la_primera


# --- carpetas y rutas ----------------------------------------------------


def test_paths_follow_the_xdg_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "conf"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    manager = build()

    assert manager.get_config_folder() == tmp_path / "conf" / "opencode"
    assert manager.get_data_folder() == tmp_path / "data" / "opencode"
    assert manager.get_cache_folder() == tmp_path / "cache" / "opencode"
    assert manager.get_auth_file() == tmp_path / "data" / "opencode" / "auth.json"
    assert manager.get_storage_folder() == tmp_path / "data" / "opencode" / "storage"


def test_the_chat_files_are_the_database_and_its_wal(tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path / "opencode"

    nombres = [p.name for p in manager.get_chat_files()]

    assert nombres == ["opencode.db", "opencode.db-wal", "opencode.db-shm"]


def test_app_data_root_follows_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.setattr("core.opencode.os.name", "posix")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))

    # Con os.name parcheado, pathlib devuelve PosixPath: se compara el texto.
    assert str(OpenCodeManager._app_data_root()) == str(tmp_path / "data")


def test_app_data_root_on_windows_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setattr("core.opencode.os.name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    assert str(OpenCodeManager._app_data_root()) == str(tmp_path / "local")


def test_the_token_snapshot_lives_under_the_app_data_root(monkeypatch, tmp_path):
    monkeypatch.setattr(OpenCodeManager, "_app_data_root", staticmethod(lambda: tmp_path))
    manager = build()

    assert manager.get_token_snapshot_dir() == tmp_path / "opencode-infinite" / "auth_snapshot"
    assert manager.get_token_snapshot_file().name == "auth.dpapi"
    assert manager.get_auth_backup_root().name == "auth"


# --- _run_cli sin binario ------------------------------------------------


def test_run_cli_without_the_binary_reports_127(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "find_opencode", lambda: None)
    monkeypatch.setattr(manager, "opencode_path", None)

    resultado = manager._run_cli(["models"])

    assert resultado.returncode == 127
    assert "não encontrado" in resultado.stderr
