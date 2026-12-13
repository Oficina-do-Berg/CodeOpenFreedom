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

import core.opencode as opencode_module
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
        r"C:\Users\alguien\opencode-infinite\bin\opencode.cmd",
        "C:/Users/alguien/opencode-infinite/bin/opencode.bat",
    ],
)
def test_the_launcher_shim_is_recognised(ruta):
    assert OpenCodeManager._is_launcher_shim(ruta) is True


@pytest.mark.parametrize(
    "ruta",
    [
        r"C:\Users\alguien\AppData\Roaming\npm\opencode.cmd",
        r"C:\Users\alguien\opencode-infinite\bin\opencode.exe",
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


# --- descubrimiento del binario ------------------------------------------


def test_find_real_binary_prefers_the_local_install_on_posix(monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(opencode_module.os, "access", lambda path, mode: True)
    binario = tmp_path / ".opencode" / "bin" / "opencode"
    binario.parent.mkdir(parents=True)
    binario.write_text("", encoding="utf-8")

    assert build()._find_real_binary() == str(binario)


def test_find_real_binary_without_any_install_on_posix(monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(opencode_module.os, "access", lambda path, mode: True)

    assert build()._find_real_binary() is None


def test_find_real_binary_checks_the_windows_candidates(monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    appdata = tmp_path / "appdata"
    for variable in ("LOCALAPPDATA", "ProgramFiles"):
        monkeypatch.setenv(variable, str(tmp_path / variable.lower()))
    monkeypatch.setenv("APPDATA", str(appdata))
    exe = appdata / "npm" / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")

    assert build()._find_real_binary() == str(exe)


def test_find_real_binary_skips_a_candidate_that_cannot_be_inspected(monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    appdata = tmp_path / "appdata"
    for variable in ("LOCALAPPDATA", "ProgramFiles"):
        monkeypatch.setenv(variable, str(tmp_path / variable.lower()))
    monkeypatch.setenv("APPDATA", str(appdata))
    original = Path.is_file

    def roto(self):
        if str(self).startswith(str(appdata)):
            raise OSError("sin permiso")
        return original(self)

    monkeypatch.setattr(Path, "is_file", roto)

    assert build()._find_real_binary() is None


def test_find_opencode_returns_the_cached_path():
    manager = build()
    manager.opencode_path = "/opt/opencode"

    assert manager.find_opencode() == "/opt/opencode"


def test_find_opencode_uses_the_real_binary(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "_find_real_binary", lambda: "/real/opencode")

    assert manager.find_opencode() == "/real/opencode"
    assert manager.opencode_path == "/real/opencode"


def test_find_opencode_ignores_the_launcher_shim(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "_find_real_binary", lambda: None)
    monkeypatch.setattr(
        opencode_module.shutil, "which",
        lambda name: r"C:\Users\alguien\opencode-infinite\bin\opencode.cmd",
    )

    assert manager.find_opencode() is None
    assert manager.opencode_path is None


def test_find_opencode_accepts_a_binary_from_the_path(monkeypatch, tmp_path):
    manager = build()
    binario = tmp_path / "opencode"
    binario.write_text("", encoding="utf-8")
    monkeypatch.setattr(manager, "_find_real_binary", lambda: None)
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: str(binario))

    assert manager.find_opencode() == str(binario)


def test_find_opencode_resolves_the_exe_next_to_the_npm_cmd(monkeypatch, tmp_path):
    manager = build()
    bin_dir = tmp_path / "node_modules" / "@opencode" / "cli" / "bin"
    bin_dir.mkdir(parents=True)
    exe = bin_dir / "opencode.exe"
    exe.write_text("", encoding="utf-8")
    cmd = tmp_path / "opencode.cmd"
    cmd.write_text("", encoding="utf-8")
    monkeypatch.setattr(manager, "_find_real_binary", lambda: None)
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: str(cmd))

    assert manager.find_opencode() == str(exe)


def test_find_opencode_reports_nothing_when_the_path_is_stale(monkeypatch, tmp_path):
    manager = build()
    monkeypatch.setattr(manager, "_find_real_binary", lambda: None)
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: str(tmp_path / "nada"))

    assert manager.find_opencode() is None


def test_cmdline_parts_of_a_process_with_broken_info_is_empty():
    class InfoRota:
        @property
        def info(self):
            raise RuntimeError("sin info")

    assert OpenCodeManager._cmdline_parts(InfoRota()) == []


def test_cmdline_joins_the_parts():
    proc = FakeProc(info={"cmdline": ["opencode.exe", "run", "--auto"]})

    assert OpenCodeManager._cmdline(proc) == "opencode.exe run --auto"


def test_same_dir_is_false_when_the_cwd_is_missing(tmp_path):
    # os.path.abspath(None) lanza TypeError; el monitor no debe romperse.
    assert OpenCodeManager._same_dir(FakeProc(cwd=None), str(tmp_path)) is False


# --- búsqueda de procesos -------------------------------------------------


class FakePsProcess:
    """Proceso de psutil con lo mínimo que usa el manager."""

    def __init__(self, pid=10, name="opencode.exe", cmdline=("opencode",),
                 cwd=None, create_time=100.0, status="running", children=()):
        self.info = {"pid": pid, "name": name, "cmdline": list(cmdline)}
        self.pid = pid
        self._cwd = cwd
        self._create_time = create_time
        self._status = status
        self._children = list(children)
        self.terminated = False
        self.killed = False

    def cwd(self):
        return self._cwd

    def create_time(self):
        return self._create_time

    def status(self):
        return self._status

    def is_running(self):
        return True

    def children(self, recursive=True):
        return self._children

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


class ExplodingInfo:
    """Proceso cuyo ``info`` no se puede leer."""

    @property
    def info(self):
        raise psutil.AccessDenied(pid=1)


@pytest.fixture
def process_list(monkeypatch):
    def install(procesos):
        monkeypatch.setattr(
            opencode_module.psutil, "process_iter", lambda attrs: iter(procesos)
        )
        return procesos

    return install


def test_find_running_pid_returns_the_cached_process_when_it_is_alive(monkeypatch):
    manager = build()
    manager.pid = 42
    manager._pid_create_time = 100.0
    proc = FakePsProcess(pid=42, create_time=100.5)
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: proc)
    monkeypatch.setattr(opencode_module.psutil, "process_iter", lambda attrs: iter([]))

    assert manager.find_running_pid() == 42


def test_find_running_pid_forgets_a_cached_process_with_another_create_time(monkeypatch):
    manager = build()
    manager.pid = 42
    manager.process = object()
    manager._pid_create_time = 100.0
    proc = FakePsProcess(pid=42, create_time=500.0)
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: proc)
    monkeypatch.setattr(opencode_module.psutil, "process_iter", lambda attrs: iter([]))

    assert manager.find_running_pid() is None
    assert manager.pid is None
    assert manager.process is None
    assert manager._pid_create_time is None


def test_find_running_pid_forgets_a_zombie(monkeypatch):
    manager = build()
    manager.pid = 42
    proc = FakePsProcess(pid=42, status=psutil.STATUS_ZOMBIE)
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: proc)
    monkeypatch.setattr(opencode_module.psutil, "process_iter", lambda attrs: iter([]))

    assert manager.find_running_pid() is None
    assert manager.pid is None


def test_find_running_pid_forgets_a_process_that_no_longer_exists(monkeypatch):
    manager = build()
    manager.pid = 42

    def muerto(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(opencode_module.psutil, "Process", muerto)
    monkeypatch.setattr(opencode_module.psutil, "process_iter", lambda attrs: iter([]))

    assert manager.find_running_pid() is None
    assert manager.pid is None


def test_find_running_pid_skips_interpreters_and_helpers(process_list):
    process_list([FakePsProcess(name="python.exe", cmdline=["python", "opencode"])])

    assert build().find_running_pid() is None


def test_find_running_pid_finds_a_plain_tui(process_list):
    process_list([FakePsProcess(pid=7, name="opencode.exe", cmdline=["opencode.exe"])])

    assert build().find_running_pid() == 7


def test_find_running_pid_ignores_a_cli_subcommand(process_list):
    process_list(
        [FakePsProcess(pid=7, name="opencode.exe", cmdline=["opencode.exe", "serve", "--service"])]
    )

    assert build().find_running_pid() is None


def test_find_running_pid_finds_the_node_tui(process_list):
    process_list(
        [
            FakePsProcess(
                pid=8,
                name="node.exe",
                cmdline=["node", "/x/node_modules/@opencode/cli/bin/opencode.js"],
            )
        ]
    )

    assert build().find_running_pid() == 8


def test_find_running_pid_ignores_another_node_script(process_list):
    process_list([FakePsProcess(pid=8, name="node.exe", cmdline=["node", "server.js"])])

    assert build().find_running_pid() is None


def test_find_running_pid_respects_the_working_folder(process_list, tmp_path):
    process_list([FakePsProcess(pid=7, cmdline=["opencode.exe"], cwd=str(tmp_path / "otro"))])

    assert build().find_running_pid(only_dir=str(tmp_path)) is None


def test_find_running_pid_accepts_a_tui_in_the_working_folder(process_list, tmp_path):
    process_list([FakePsProcess(pid=7, cmdline=["opencode.exe"], cwd=str(tmp_path))])

    assert build().find_running_pid(only_dir=str(tmp_path)) == 7


def test_find_running_pid_survives_a_process_that_cannot_be_read(process_list):
    process_list([ExplodingInfo()])

    assert build().find_running_pid() is None


def test_find_running_pid_survives_the_whole_enumeration_failing(monkeypatch):
    def roto(attrs):
        raise RuntimeError("psutil roto")

    monkeypatch.setattr(opencode_module.psutil, "process_iter", roto)

    assert build().find_running_pid() is None


def test_find_service_pid_ignores_other_binaries(process_list):
    process_list([FakePsProcess(name="python.exe", cmdline=["python", "serve", "--service"])])

    assert build().find_service_pid() is None


def test_find_service_pid_finds_the_background_service(process_list):
    process_list(
        [FakePsProcess(pid=5, name="opencode.exe", cmdline=["opencode.exe", "serve", "--service"])]
    )

    assert build().find_service_pid() == 5


def test_find_service_pid_ignores_the_standalone_session_server(process_list):
    process_list(
        [FakePsProcess(pid=5, name="opencode.exe", cmdline=["opencode.exe", "run", "--standalone"])]
    )

    assert build().find_service_pid() is None


def test_find_service_pid_survives_an_unreadable_process(process_list):
    process_list([ExplodingInfo()])

    assert build().find_service_pid() is None


def test_find_service_pid_survives_the_whole_enumeration_failing(monkeypatch):
    monkeypatch.setattr(
        opencode_module.psutil, "process_iter",
        lambda attrs: (_ for _ in ()).throw(RuntimeError("psutil roto")),
    )

    assert build().find_service_pid() is None


def test_is_running_uses_the_working_dir_by_default():
    manager = build()
    manager.working_dir = "/proyecto"
    vistos = []

    def fake_find(only_dir=None):
        vistos.append(only_dir)
        return 1

    manager.find_running_pid = fake_find

    assert manager.is_running() is True
    assert vistos == ["/proyecto"]
    assert manager.is_running(only_dir="/otro") is True
    assert vistos[-1] == "/otro"


def test_is_service_running_reads_find_service_pid():
    manager = build()
    manager.find_service_pid = lambda: 3

    assert manager.is_service_running() is True

    manager.find_service_pid = lambda: None

    assert manager.is_service_running() is False


# --- árbol de procesos y parada -------------------------------------------


def test_kill_tree_terminates_the_children_and_the_parent(monkeypatch):
    hijo = FakePsProcess(pid=2)
    padre = FakePsProcess(pid=1, children=[hijo])
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: padre)
    monkeypatch.setattr(
        opencode_module.psutil, "wait_procs",
        lambda procs, timeout: (procs, []),
    )

    assert build()._kill_tree(1) is True
    assert hijo.terminated is True
    assert padre.terminated is True


def test_kill_tree_kills_whatever_survives_the_grace_period(monkeypatch):
    padre = FakePsProcess(pid=1)
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: padre)
    monkeypatch.setattr(
        opencode_module.psutil, "wait_procs",
        lambda procs, timeout: ([], [padre]),
    )

    assert build()._kill_tree(1) is True
    assert padre.terminated is True
    assert padre.killed is True


def test_kill_tree_of_a_process_that_no_longer_exists_is_false(monkeypatch):
    def muerto(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(opencode_module.psutil, "Process", muerto)

    assert build()._kill_tree(1) is False


def test_kill_tree_ignores_processes_that_die_while_being_stopped(monkeypatch):
    hijo = FakePsProcess(pid=2)
    padre = FakePsProcess(pid=1, children=[hijo])
    monkeypatch.setattr(opencode_module.psutil, "Process", lambda pid: padre)

    def denegado():
        raise psutil.AccessDenied(pid=2)

    monkeypatch.setattr(hijo, "terminate", denegado)
    monkeypatch.setattr(padre, "terminate", denegado)
    monkeypatch.setattr(padre, "kill", denegado)
    monkeypatch.setattr(
        opencode_module.psutil, "wait_procs",
        lambda procs, timeout: ([], [padre]),
    )

    assert build()._kill_tree(1) is True


class FakeSubprocess:
    """Popen falso para el cierre del TUI."""

    def __init__(self, pid=99, poll_result=None, terminate_error=None,
                 wait_error=None, kill_error=None):
        self.pid = pid
        self._poll = poll_result
        self._terminate_error = terminate_error
        self._wait_error = wait_error
        self._kill_error = kill_error
        self.terminated = False
        self.killed = False
        self.waited = False

    def poll(self):
        return self._poll

    def terminate(self):
        self.terminated = True
        if self._terminate_error:
            raise self._terminate_error

    def wait(self, timeout=None):
        self.waited = True
        if self._wait_error:
            raise self._wait_error

    def kill(self):
        self.killed = True
        if self._kill_error:
            raise self._kill_error


def stop_manager(monkeypatch, target, pid=None, working_dir=None, process=None):
    manager = build()
    manager.pid = pid
    manager.working_dir = working_dir
    manager.process = process
    manager.find_running_pid = lambda only_dir=None: target
    asesinados = []
    manager._kill_tree = lambda objetivo: asesinados.append(objetivo) or True
    monkeypatch.setattr(opencode_module.psutil, "pid_exists", lambda pid: False)
    return manager, asesinados


def test_stop_without_a_known_tui_does_nothing(monkeypatch):
    manager, asesinados = stop_manager(monkeypatch, target=None)

    assert manager.stop() is False
    assert asesinados == []


def test_stop_kills_the_pid_of_this_launcher(monkeypatch):
    manager, asesinados = stop_manager(monkeypatch, target=42, pid=42)

    assert manager.stop() is True
    assert asesinados == [42]
    assert manager.pid is None
    assert manager.process is None
    assert manager._pid_create_time is None


def test_stop_falls_back_to_a_tui_in_the_same_folder(monkeypatch):
    manager, asesinados = stop_manager(monkeypatch, target=7, working_dir="/proyecto")

    assert manager.stop() is True
    assert asesinados == [7]


def test_stop_with_force_all_accepts_any_tui(monkeypatch):
    manager, asesinados = stop_manager(monkeypatch, target=8)

    assert manager.stop(force_all=True) is True
    assert asesinados == [8]


def test_stop_closes_the_console_started_on_linux(monkeypatch):
    proceso = FakeSubprocess(pid=99)
    manager, asesinados = stop_manager(
        monkeypatch, target=7, working_dir="/proyecto", process=proceso
    )

    assert manager.stop() is True
    assert asesinados == [7]
    assert proceso.terminated is True
    assert proceso.waited is True


def test_stop_kills_the_console_when_terminate_fails(monkeypatch):
    proceso = FakeSubprocess(pid=99, terminate_error=OSError("sin consola"))
    manager, _ = stop_manager(monkeypatch, target=7, working_dir="/proyecto", process=proceso)

    assert manager.stop() is True
    assert proceso.killed is True


def test_stop_kills_the_console_when_wait_times_out(monkeypatch):
    proceso = FakeSubprocess(pid=99, wait_error=subprocess.TimeoutExpired("x", 3))
    manager, _ = stop_manager(monkeypatch, target=7, working_dir="/proyecto", process=proceso)

    assert manager.stop() is True
    assert proceso.killed is True


def test_stop_survives_a_console_that_cannot_be_killed(monkeypatch):
    proceso = FakeSubprocess(
        pid=99,
        terminate_error=OSError("sin consola"),
        kill_error=OSError("sin permisos"),
    )
    manager, _ = stop_manager(monkeypatch, target=7, working_dir="/proyecto", process=proceso)

    assert manager.stop() is True
    assert proceso.killed is True


def test_stop_keeps_waiting_until_the_process_disappears(monkeypatch):
    manager, asesinados = stop_manager(monkeypatch, target=42, pid=42)
    intentos = iter([True, False])
    monkeypatch.setattr(opencode_module.psutil, "pid_exists", lambda pid: next(intentos))
    dormidas = []
    monkeypatch.setattr(opencode_module.time, "sleep", dormidas.append)

    assert manager.stop() is True
    assert len(dormidas) == 1


# --- servicio de background ----------------------------------------------


def test_stop_service_is_a_noop_without_a_service(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "find_service_pid", lambda: None)
    monkeypatch.setattr(manager, "supports_service", lambda: pytest.fail("no debe preguntar"))

    assert manager.stop_service() is True


def test_stop_service_uses_the_cli_when_it_exists(monkeypatch):
    manager = build()
    pids = iter([9, None])
    monkeypatch.setattr(manager, "find_service_pid", lambda: next(pids))
    monkeypatch.setattr(manager, "supports_service", lambda: True)
    llamadas = []
    monkeypatch.setattr(
        manager, "_run_cli",
        lambda args, **kwargs: llamadas.append(args) or cli_result(),
    )
    monkeypatch.setattr(opencode_module.time, "sleep", lambda seconds: None)

    assert manager.stop_service() is True
    assert llamadas == [["service", "stop"]]


def test_stop_service_kills_the_service_that_refuses_to_stop(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "find_service_pid", lambda: 9)
    monkeypatch.setattr(manager, "supports_service", lambda: False)
    monkeypatch.setattr(opencode_module.time, "sleep", lambda seconds: None)
    asesinados = []
    manager._kill_tree = lambda pid: asesinados.append(pid) or True

    assert manager.stop_service() is True
    assert asesinados == [9]


def test_restart_service_needs_a_service_subcommand(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_service", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", lambda args, **kwargs: pytest.fail("no debe correr"))

    assert manager.restart_service() is False


def test_restart_service_passes_the_proxy_to_the_cli(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_service", lambda: True)
    llamadas = []

    def fake_run(args, proxy_url=None, timeout=None):
        llamadas.append((args, proxy_url, timeout))
        return cli_result()

    monkeypatch.setattr(manager, "_run_cli", fake_run)

    assert manager.restart_service(proxy_url="http://127.0.0.1:40000") is True
    assert llamadas == [
        (["service", "restart"], "http://127.0.0.1:40000", 20)
    ]


def test_restart_service_reports_a_failed_restart(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_service", lambda: True)
    monkeypatch.setattr(
        manager, "_run_cli",
        lambda args, **kwargs: cli_result(stderr="boom", returncode=1),
    )

    assert manager.restart_service() is False


def test_restart_service_reads_the_stdout_when_stderr_is_empty(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_service", lambda: True)
    monkeypatch.setattr(
        manager, "_run_cli",
        lambda args, **kwargs: cli_result(stdout="aviso", returncode=1),
    )

    assert manager.restart_service() is False


# --- ejecución del CLI ----------------------------------------------------


class FakeCliProc:
    """Popen falso: reproduce las respuestas de ``communicate``."""

    def __init__(self, results, returncode=0, pid=321, wait_error=None):
        self.pid = pid
        self.returncode = returncode
        self._results = list(results)
        self._wait_error = wait_error
        self.terminated = False
        self.killed = False

    def communicate(self, timeout=None):
        value = self._results.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        if self._wait_error:
            raise self._wait_error
        return self.returncode

    def kill(self):
        self.killed = True


def test_run_cli_builds_the_command_and_the_environment(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        capturado["kwargs"] = kwargs
        return FakeCliProc([("salida", "aviso")], returncode=0)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)

    resultado = manager._run_cli(
        ["models"], proxy_url="http://127.0.0.1:40000", cwd="/proyecto", timeout=30
    )

    assert resultado.returncode == 0
    assert resultado.stdout == "salida"
    assert resultado.stderr == "aviso"
    assert capturado["cmd"] == ["/opt/opencode", "models"]
    assert capturado["kwargs"]["cwd"] == "/proyecto"
    assert capturado["kwargs"]["env"]["HTTP_PROXY"] == "http://127.0.0.1:40000"
    assert capturado["kwargs"]["stdin"] == subprocess.DEVNULL
    assert capturado["kwargs"]["encoding"] == "utf-8"
    assert capturado["kwargs"]["creationflags"] == opencode_module._CREATE_NO_WINDOW


def test_run_cli_uses_the_working_dir_when_no_cwd_is_given(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    manager.working_dir = "/proyecto"
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado.update(kwargs)
        return FakeCliProc([("", "")])

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)

    manager._run_cli(["models"])

    assert capturado["cwd"] == "/proyecto"


def test_run_cli_finds_the_binary_when_it_is_not_cached(monkeypatch):
    manager = build()
    capturado = {}

    def fake_find():
        manager.opencode_path = "/encontrado"

    monkeypatch.setattr(manager, "find_opencode", fake_find)

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        return FakeCliProc([("", "")])

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)

    manager._run_cli(["models"])

    assert capturado["cmd"][0] == "/encontrado"


def test_run_cli_delegates_to_the_idle_reader(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    visto = {}

    def fake_popen(cmd, **kwargs):
        return FakeCliProc([("", "")])

    def fake_idle(proc, cmd, timeout, idle_timeout):
        visto.update(proc=proc, cmd=cmd, timeout=timeout, idle_timeout=idle_timeout)
        return "resultado-idle"

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(manager, "_communicate_with_idle", fake_idle)

    resultado = manager._run_cli(["run"], timeout=10, idle_timeout=5)

    assert resultado == "resultado-idle"
    assert visto["timeout"] == 10
    assert visto["idle_timeout"] == 5


def test_run_cli_on_timeout_kills_the_tree_and_reports_124(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    proc = FakeCliProc(
        [subprocess.TimeoutExpired("opencode", 5), ("parcial", "")],
        returncode=None,
    )
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    asesinados = []
    manager._kill_tree = lambda pid: asesinados.append(pid) or True

    resultado = manager._run_cli(["run"], timeout=5)

    assert resultado.returncode == 124
    assert resultado.stdout == "parcial"
    assert resultado.stderr == "\n[timeout]"
    assert asesinados == [proc.pid]


def test_run_cli_on_timeout_survives_a_second_timeout(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    proc = FakeCliProc(
        [subprocess.TimeoutExpired("x", 5), subprocess.TimeoutExpired("x", 5)],
        returncode=None,
    )
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    manager._kill_tree = lambda pid: True

    resultado = manager._run_cli(["run"], timeout=5)

    assert resultado.returncode == 124
    assert resultado.stdout == ""
    assert resultado.stderr == "\n[timeout]"


def test_run_cli_reports_a_missing_binary_from_popen(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"

    def fake_popen(cmd, **kwargs):
        raise FileNotFoundError(cmd)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)

    resultado = manager._run_cli(["models"])

    assert resultado.returncode == 127
    assert "não encontrado" in resultado.stderr


def test_run_cli_turns_an_unexpected_error_into_1(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    proc = FakeCliProc([RuntimeError("boom")], returncode=None)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    asesinados = []
    manager._kill_tree = lambda pid: asesinados.append(pid) or True

    resultado = manager._run_cli(["models"])

    assert resultado.returncode == 1
    assert resultado.stderr == "boom"
    assert asesinados == [proc.pid]


def test_run_cli_does_not_kill_a_process_that_already_exited(monkeypatch):
    manager = build()
    manager.opencode_path = "/opt/opencode"
    proc = FakeCliProc([RuntimeError("boom")], returncode=0)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    manager._kill_tree = lambda pid: pytest.fail("no debe matar")

    assert manager._run_cli(["models"]).returncode == 1


# --- lectura con inactividad ----------------------------------------------


class FakePipe:
    """Tubo de lectura: entrega líneas, luego un error opcional y al final ''."""

    def __init__(self, lines=(), error=None, close_error=None):
        self._lines = list(lines)
        self._error = error
        self._close_error = close_error
        self.closed = False

    def readline(self):
        if self._lines:
            return self._lines.pop(0)
        if self._error:
            error = self._error
            self._error = None
            raise error
        return ""

    def close(self):
        self.closed = True
        if self._close_error:
            raise self._close_error


class IdleProc:
    """Proceso falso para el lector con inactividad."""

    def __init__(self, returncode=None, stdout=None, stderr=None, poll_sequence=None):
        self.pid = 55
        self.returncode = returncode
        self.stdout = stdout or FakePipe()
        self.stderr = stderr or FakePipe()
        self._polls = list(poll_sequence) if poll_sequence else None

    def poll(self):
        if self._polls:
            return self._polls.pop(0)
        return self.returncode


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(opencode_module.time, "time", fake.time)
    monkeypatch.setattr(opencode_module.time, "sleep", fake.sleep)
    return fake


def test_communicate_with_idle_collects_both_streams(clock):
    manager = build()
    proc = IdleProc(
        returncode=0,
        stdout=FakePipe(["uno\n", "dos\n"]),
        stderr=FakePipe(["aviso\n"]),
    )

    resultado = manager._communicate_with_idle(proc, ["opencode"], timeout=10, idle_timeout=5)

    assert resultado.returncode == 0
    assert resultado.stdout == "uno\ndos\n"
    assert resultado.stderr == "aviso\n"


def test_communicate_with_idle_stops_at_the_total_timeout(clock):
    manager = build()
    proc = IdleProc(returncode=None, poll_sequence=[None] * 20)
    asesinados = []
    manager._kill_tree = lambda pid: asesinados.append(pid) or True

    resultado = manager._communicate_with_idle(proc, ["opencode"], timeout=1, idle_timeout=100)

    assert resultado.returncode == 124
    assert resultado.stderr.endswith("\n[timeout]")
    assert asesinados == [proc.pid]


def test_communicate_with_idle_stops_when_the_output_goes_silent(clock):
    manager = build()
    proc = IdleProc(returncode=None, poll_sequence=[None] * 20)
    manager._kill_tree = lambda pid: True

    resultado = manager._communicate_with_idle(proc, ["opencode"], timeout=100, idle_timeout=1)

    assert resultado.returncode == 124


def test_communicate_with_idle_survives_broken_pipes(clock):
    manager = build()
    proc = IdleProc(
        returncode=0,
        stdout=FakePipe(error=ValueError("cerrado"), close_error=OSError("sin tubo")),
        stderr=FakePipe(error=OSError("roto")),
    )

    resultado = manager._communicate_with_idle(proc, ["opencode"], timeout=10, idle_timeout=5)

    assert resultado.returncode == 0
    assert resultado.stdout == ""


# --- start ----------------------------------------------------------------


@pytest.fixture
def start_env(monkeypatch, tmp_path):
    """Prepara un manager listo para abrir el TUI sin tocar nada real."""
    manager = build()
    manager.opencode_path = "/opt/opencode"
    manager.is_running = lambda only_dir=None: False
    monkeypatch.setattr(opencode_module.time, "sleep", lambda seconds: None)
    return manager


def test_start_refuses_when_the_tui_is_already_running_in_the_folder(start_env):
    start_env.is_running = lambda only_dir=None: True
    start_env.working_dir = "/proyecto"

    assert start_env.start() is False


def test_start_reports_when_the_binary_is_missing(start_env, monkeypatch):
    start_env.opencode_path = None
    monkeypatch.setattr(start_env, "find_opencode", lambda: None)

    assert start_env.start() is False


def test_start_opens_a_windows_console_with_the_standalone_flag(start_env, monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: True)
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        capturado["kwargs"] = kwargs
        return FakeCliProc([("", "")], returncode=None, pid=77)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        opencode_module.psutil, "Process",
        lambda pid: type("P", (), {"create_time": lambda self: 123.0})(),
    )

    assert start_env.start(folder=str(tmp_path), proxy_url="http://127.0.0.1:1") is True

    assert capturado["cmd"] == ["/opt/opencode", "--standalone"]
    assert capturado["kwargs"]["creationflags"] == opencode_module._CREATE_NEW_CONSOLE
    assert capturado["kwargs"]["env"]["HTTP_PROXY"] == "http://127.0.0.1:1"
    assert start_env.working_dir == str(tmp_path)
    assert start_env.pid == 77
    assert start_env._pid_create_time == 123.0


def test_start_continues_the_last_session_without_standalone(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        return FakeCliProc([("", "")], returncode=None, pid=78)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        opencode_module.psutil, "Process",
        lambda pid: type("P", (), {"create_time": lambda self: 1.0})(),
    )

    assert start_env.start(continue_session=True) is True
    assert capturado["cmd"] == ["/opt/opencode", "--continue"]


def test_start_pins_a_session_by_id(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        return FakeCliProc([("", "")], returncode=None, pid=79)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        opencode_module.psutil, "Process",
        lambda pid: type("P", (), {"create_time": lambda self: 1.0})(),
    )

    assert start_env.start(session_id="ses_123") is True
    assert capturado["cmd"] == ["/opt/opencode", "--session", "ses_123"]


def test_start_without_a_terminal_on_linux_reports_it(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: None)

    assert start_env.start() is False


def test_start_finds_the_pid_of_the_new_terminal_on_linux(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["konsole", *command])
    capturado = {}

    def fake_popen(cmd, **kwargs):
        capturado["cmd"] = cmd
        return FakeCliProc([("", "")], returncode=None, pid=123)

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(start_env, "find_running_pid", lambda only_dir=None: 456)
    monkeypatch.setattr(
        opencode_module.psutil, "Process",
        lambda pid: type("P", (), {"create_time": lambda self: 9.0})(),
    )

    assert start_env.start() is True
    assert capturado["cmd"] == ["konsole", "/opt/opencode"]
    assert start_env.pid == 456
    assert start_env._pid_create_time == 9.0


def test_start_retries_without_pinning_the_conversation(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc([("", "")], returncode=1, pid=123)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    start_env.find_running_pid = lambda only_dir=None: None
    original = OpenCodeManager.start
    reintentos = []

    def fake_start(self, folder=None, proxy_url=None, continue_session=False,
                   session_id=None, _allow_standalone=True):
        reintentos.append((folder, proxy_url, continue_session, session_id, _allow_standalone))
        return True

    monkeypatch.setattr(OpenCodeManager, "start", fake_start)

    assert original(start_env, continue_session=True) is True
    assert reintentos == [(None, None, False, None, True)]


def test_start_retries_without_standalone(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: True)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc([("", "")], returncode=1, pid=123)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    start_env.find_running_pid = lambda only_dir=None: None
    original = OpenCodeManager.start
    reintentos = []

    def fake_start(self, folder=None, proxy_url=None, continue_session=False,
                   session_id=None, _allow_standalone=True):
        reintentos.append(_allow_standalone)
        return True

    monkeypatch.setattr(OpenCodeManager, "start", fake_start)

    assert original(start_env) is True
    assert reintentos == [False]


def test_start_gives_up_when_the_tui_closes_at_once(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc([("", "")], returncode=1, pid=123)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    start_env.find_running_pid = lambda only_dir=None: None

    assert start_env.start() is False
    assert start_env.pid is None
    assert start_env.process is None


def test_start_closes_the_console_of_a_tui_that_closes_at_once(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc([("", "")], returncode=None, pid=123)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    start_env.find_running_pid = lambda only_dir=None: None

    assert start_env.start() is False
    assert proc.terminated is True


def test_start_reports_an_exception_from_popen(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)

    def fake_popen(cmd, **kwargs):
        raise OSError("sin consola")

    monkeypatch.setattr(opencode_module.subprocess, "Popen", fake_popen)

    assert start_env.start() is False
    assert start_env.pid is None
    assert start_env.process is None


def test_start_ignores_a_failed_create_time_read(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "nt")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    proc = FakeCliProc([("", "")], returncode=None, pid=80)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)

    def roto(pid):
        raise RuntimeError("psutil sin datos")

    monkeypatch.setattr(opencode_module.psutil, "Process", roto)

    assert start_env.start() is True
    assert start_env.pid == 80
    assert start_env._pid_create_time is None


def test_start_ignores_a_pid_that_vanishes_on_linux(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc([("", "")], returncode=None, pid=123)
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    monkeypatch.setattr(start_env, "find_running_pid", lambda only_dir=None: 456)

    def roto(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(opencode_module.psutil, "Process", roto)

    assert start_env.start() is True
    assert start_env.pid == 456
    assert start_env._pid_create_time is None


def test_start_kills_the_console_when_waiting_for_it_times_out(start_env, monkeypatch):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(start_env, "supports_standalone", lambda: False)
    monkeypatch.setattr(start_env, "_terminal_command", lambda command: ["xterm", *command])
    proc = FakeCliProc(
        [("", "")],
        returncode=None,
        pid=123,
        wait_error=subprocess.TimeoutExpired("x", 3),
    )
    monkeypatch.setattr(opencode_module.subprocess, "Popen", lambda cmd, **kwargs: proc)
    start_env.find_running_pid = lambda only_dir=None: None

    assert start_env.start() is False
    assert proc.killed is True


# --- terminal y escritorio ------------------------------------------------


def test_terminal_command_uses_the_first_installed_emulator(monkeypatch, tmp_path):
    manager = build()
    manager.working_dir = str(tmp_path)
    monkeypatch.setattr(
        opencode_module.shutil, "which",
        lambda name: "/usr/bin/kitty" if name == "kitty" else None,
    )

    assert manager._terminal_command(["opencode"]) == [
        "/usr/bin/kitty", "--directory", str(tmp_path), "opencode",
    ]


def test_terminal_command_without_an_emulator_is_none(monkeypatch):
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: None)

    assert build()._terminal_command(["opencode"]) is None


def desktop_env(monkeypatch, tmp_path, stdout="/home/u/Escritorio", returncode=0):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: "/usr/bin/xdg-user-dir")
    monkeypatch.setattr(
        opencode_module.subprocess, "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], returncode, stdout, ""),
    )


def test_desktop_dir_uses_xdg_user_dir(monkeypatch, tmp_path):
    desktop_env(monkeypatch, tmp_path, stdout="/home/u/Escritorio")

    assert str(OpenCodeManager._desktop_dir()) == "/home/u/Escritorio"


def test_desktop_dir_falls_back_when_xdg_fails(monkeypatch, tmp_path):
    desktop_env(monkeypatch, tmp_path, stdout="/home/u/Escritorio", returncode=1)
    (tmp_path / "home" / "Desktop").mkdir(parents=True)

    assert OpenCodeManager._desktop_dir() == tmp_path / "home" / "Desktop"


def test_desktop_dir_ignores_a_relative_answer(monkeypatch, tmp_path):
    desktop_env(monkeypatch, tmp_path, stdout="Escritorio")

    assert OpenCodeManager._desktop_dir() == tmp_path / "home"


def test_desktop_dir_survives_a_broken_xdg_user_dir(monkeypatch, tmp_path):
    desktop_env(monkeypatch, tmp_path)

    def roto(*args, **kwargs):
        raise subprocess.TimeoutExpired("xdg-user-dir", 3)

    monkeypatch.setattr(opencode_module.subprocess, "run", roto)

    assert OpenCodeManager._desktop_dir() == tmp_path / "home"


def test_desktop_dir_without_xdg_user_dir_uses_desktop_or_home(monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_module.os, "name", "posix")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(opencode_module.shutil, "which", lambda name: None)

    assert OpenCodeManager._desktop_dir() == tmp_path / "home"

    (tmp_path / "home" / "Desktop").mkdir(parents=True)

    assert OpenCodeManager._desktop_dir() == tmp_path / "home" / "Desktop"


# --- probe ----------------------------------------------------------------


class ScriptedRunCli:
    """Reemplaza _run_cli y devuelve resultados en orden."""

    def __init__(self, *resultados):
        self.calls = []
        self.resultados = list(resultados)

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), kwargs))
        if len(self.resultados) > 1:
            return self.resultados.pop(0)
        return self.resultados[0]


def test_probe_can_be_disabled(monkeypatch):
    manager = build(probe_enabled=False)
    monkeypatch.setattr(manager, "_run_cli", lambda args, **kwargs: pytest.fail("no debe correr"))

    assert manager.probe("http://p") == ("ok", "probe desativado")


def test_probe_builds_the_real_call(monkeypatch):
    manager = build(probe_model="p/m", probe_timeout=30)
    monkeypatch.setattr(manager, "supports_archived", lambda: True)
    monkeypatch.setattr(manager, "supports_standalone", lambda: True)
    run = ScriptedRunCli(cli_result(stdout="pong"))
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.probe("http://p", cwd="/proyecto") == ("ok", "")

    args, kwargs = run.calls[0]
    assert args == [
        "run", "--format", "json", "--title", "ocinfinite-probe", "--auto",
        "--archived", "--model", "p/m", "--standalone",
        "Reply with exactly the word: pong",
    ]
    assert kwargs["proxy_url"] == "http://p"
    assert kwargs["cwd"] == "/proyecto"
    assert kwargs["timeout"] == 30


def test_probe_without_optional_flags(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    run = ScriptedRunCli(cli_result(stdout="pong"))
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.probe("http://p", model="x/y") == ("ok", "")

    args = run.calls[0][0]
    assert "--archived" not in args
    assert "--standalone" not in args
    assert args[-3:] == ["--model", "x/y", "Reply with exactly the word: pong"]


def test_probe_deletes_its_session(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    run = ScriptedRunCli(
        cli_result(stdout='{"type":"text","text":"pong"}\nses_abc\npong'),
        cli_result(),
    )
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.probe("http://p") == ("ok", "")
    assert run.calls[1][0] == ["session", "delete", "ses_abc"]


def test_probe_deletes_its_session_with_standalone_first(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: True)
    run = ScriptedRunCli(cli_result(stdout="ses_xyz pong"), cli_result())
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.probe("http://p")[0] == "ok"
    assert run.calls[1][0] == ["--standalone", "session", "delete", "ses_xyz"]


def test_probe_keeps_its_session_when_debug_is_on(monkeypatch):
    manager = build(debug_keep_probe_sessions=True)
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    run = ScriptedRunCli(cli_result(stdout="ses_abc pong"))
    monkeypatch.setattr(manager, "_run_cli", run)

    manager.probe("http://p")

    assert len(run.calls) == 1


def test_probe_marks_a_limit_event_as_burned(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    salida = json.dumps(
        {"type": "error", "error": {"type": "FreeUsageLimitError", "message": "cuota agotada"}}
    )
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout=salida, returncode=1))
    )

    assert manager.probe("http://p") == ("burned", "cuota agotada")


def test_probe_uses_the_stdout_when_the_limit_has_no_message(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    salida = json.dumps({"type": "error", "error": {"type": "FreeUsageLimitError"}})
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout=salida, returncode=1))
    )

    estado, detalle = manager.probe("http://p")

    assert estado == "burned"
    assert "FreeUsageLimitError" in detalle


def test_probe_without_pong_is_broken(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout="respuesta cualquiera"))
    )

    estado, detalle = manager.probe("http://p")

    assert estado == "broken"
    assert "pong" in detalle


def test_probe_timeout_is_reported(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result(returncode=124)))

    assert manager.probe("http://p") == ("timeout", "o probe não respondeu a tempo")


def test_probe_marks_a_quota_error_in_stderr_as_burned(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(
        manager,
        "_run_cli",
        ScriptedRunCli(cli_result(stderr="free usage limit reached", returncode=1)),
    )

    assert manager.probe("http://p") == ("burned", "free usage limit reached")


def test_probe_reports_any_other_failure_as_broken(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_archived", lambda: False)
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stderr="boom", returncode=1))
    )

    estado, detalle = manager.probe("http://p")

    assert estado == "broken"
    assert "boom" in detalle


# --- resume ---------------------------------------------------------------


def test_resume_can_be_disabled(monkeypatch):
    manager = build(auto_continue=False)
    monkeypatch.setattr(manager, "_run_cli", lambda args, **kwargs: pytest.fail("no debe correr"))

    assert manager.resume("http://p") == ("ok", "auto_continue desativado")


def test_resume_builds_the_real_call(monkeypatch):
    manager = build(resume_auto=True, resume_timeout=42, resume_idle=7)
    monkeypatch.setattr(manager, "supports_standalone", lambda: True)
    run = ScriptedRunCli(cli_result())
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.resume("http://p", cwd="/proyecto", model="p/m", session_id="ses_1") == ("ok", "")

    args, kwargs = run.calls[0]
    assert args == ["run", "--auto", "--standalone", "-m", "p/m", "-s", "ses_1", "continue"]
    assert kwargs["proxy_url"] == "http://p"
    assert kwargs["cwd"] == "/proyecto"
    assert kwargs["timeout"] == 42
    assert kwargs["idle_timeout"] == 7


def test_resume_continues_the_last_session_without_idle(monkeypatch):
    manager = build(resume_auto=False, resume_idle=0, resume_msg="seguí")
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    run = ScriptedRunCli(cli_result())
    monkeypatch.setattr(manager, "_run_cli", run)

    assert manager.resume("http://p") == ("ok", "")

    args, kwargs = run.calls[0]
    assert args == ["run", "-c", "seguí"]
    assert kwargs["idle_timeout"] is None


def test_resume_reports_a_limit_event(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    salida = json.dumps(
        {"type": "error", "error": {"type": "FreeUsageLimitError", "message": "sin cuota"}}
    )
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout=salida, returncode=1))
    )

    estado, detalle = manager.resume("http://p")

    assert estado == "limit"
    assert "sin cuota" in detalle


def test_resume_reports_auth_from_the_event(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    salida = json.dumps(
        {"type": "error", "error": {"type": "AuthError", "message": "not logged in"}}
    )
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout=salida, returncode=1))
    )

    estado, detalle = manager.resume("http://p")

    assert estado == "auth"
    assert "not logged in" in detalle


def test_resume_of_a_finished_turn_is_ok(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result()))

    assert manager.resume("http://p") == ("ok", "")


def test_resume_timeout_is_reported(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result(returncode=124)))

    assert manager.resume("http://p") == ("timeout", "a retomada não respondeu a tempo")


@pytest.mark.parametrize(
    "stderr",
    [
        "free usage limit reached",
        "out of usage",
        "insufficient credits",
        "payment required",
        "ip is blocked",
        "403 from region",
    ],
)
def test_resume_reads_a_quota_limit_from_stderr(monkeypatch, stderr):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result(stderr=stderr, returncode=1)))

    assert manager.resume("http://p")[0] == "limit"


@pytest.mark.parametrize(
    "stderr",
    [
        "no session found",
        "session not found",
        "no such session",
        "session does not exist",
        "unknown session",
        "nothing to continue",
    ],
)
def test_resume_without_a_session(monkeypatch, stderr):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result(stderr=stderr, returncode=1)))

    assert manager.resume("http://p")[0] == "no_session"


@pytest.mark.parametrize(
    "stderr",
    ["unauthorized", "not logged in", "authentication failed", "please login", "sign in first"],
)
def test_resume_without_credentials(monkeypatch, stderr):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(manager, "_run_cli", ScriptedRunCli(cli_result(stderr=stderr, returncode=1)))

    assert manager.resume("http://p")[0] == "auth"


def test_resume_reads_the_session_error_from_stdout(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(
        manager,
        "_run_cli",
        ScriptedRunCli(cli_result(stdout="no session found", stderr="", returncode=1)),
    )

    estado, detalle = manager.resume("http://p")

    assert estado == "no_session"
    assert "no session found" in detalle


def test_resume_reports_any_other_error(monkeypatch):
    manager = build()
    monkeypatch.setattr(manager, "supports_standalone", lambda: False)
    monkeypatch.setattr(
        manager, "_run_cli", ScriptedRunCli(cli_result(stdout="raro", stderr="boom", returncode=1))
    )

    estado, detalle = manager.resume("http://p")

    assert estado == "error"
    assert "boom" in detalle


# --- base de datos de sesiones -------------------------------------------


def test_connect_db_reports_an_unavailable_database(monkeypatch, tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path
    (tmp_path / "opencode.db").write_text("x", encoding="utf-8")

    def roto(*args, **kwargs):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(opencode_module.sqlite3, "connect", roto)

    assert manager._connect_db() is None


def test_latest_session_survives_a_cwd_that_cannot_be_normalised(tmp_path):
    manager, _ = manager_with_db(
        tmp_path, [("ses", None, MODELO, str(tmp_path), 0, 1)]
    )

    # os.path.abspath(123) lanza TypeError: se ignora el filtro de carpeta.
    assert manager.latest_session(cwd=123)[0] == "ses"


def test_latest_session_of_a_database_without_tables_is_empty(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    sqlite3.connect(carpeta / "opencode.db").close()
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.latest_session() == (None, None, None)


def test_latest_session_skips_a_row_with_a_broken_directory(tmp_path, monkeypatch):
    manager, _ = manager_with_db(
        tmp_path,
        [
            ("mala", None, MODELO, "rompe", 0, 900),
            ("buena", None, MODELO, str(tmp_path), 0, 100),
        ],
    )
    original = opencode_module.os.path.abspath

    def roto(path):
        if path == "rompe":
            raise TypeError("raro")
        return original(path)

    monkeypatch.setattr(opencode_module.os.path, "abspath", roto)

    assert manager.latest_session(cwd=str(tmp_path))[0] == "buena"


def test_model_last_used_without_a_database_is_empty(tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path / "no-existe"

    assert manager.model_last_used() == {}


def test_model_last_used_of_a_database_without_tables_is_empty(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    sqlite3.connect(carpeta / "opencode.db").close()
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.model_last_used() == {}


def test_set_session_model_without_a_database_is_false(tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path / "no-existe"

    assert manager.set_session_model("ses", "p/m") is False


def test_set_session_model_reports_an_unavailable_database(monkeypatch, tmp_path):
    manager = build()
    manager.get_data_folder = lambda: tmp_path
    (tmp_path / "opencode.db").write_text("x", encoding="utf-8")

    def roto(*args, **kwargs):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(opencode_module.sqlite3, "connect", roto)

    assert manager.set_session_model("ses", "p/m") is False


def test_set_session_model_survives_a_database_without_tables(tmp_path):
    carpeta = tmp_path / "opencode"
    carpeta.mkdir()
    sqlite3.connect(carpeta / "opencode.db").close()
    manager = build()
    manager.get_data_folder = lambda: carpeta

    assert manager.set_session_model("ses", "p/m") is False


# --- model.json del TUI ---------------------------------------------------


def test_the_tui_state_lives_under_home(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    assert build().get_tui_model_state_path() == (
        tmp_path / ".local" / "state" / "opencode" / "model.json"
    )


def test_writing_the_tui_state_reports_a_broken_folder(tmp_path):
    archivo = tmp_path / "archivo"
    archivo.write_text("", encoding="utf-8")
    manager = build()
    manager.get_tui_model_state_path = lambda: archivo / "model.json"

    assert manager._write_tui_model_state({"recent": []}) is False


def test_set_tui_model_needs_a_provider_and_a_model():
    manager = build()

    assert manager.set_tui_model(None) is False
    assert manager.set_tui_model("") is False
    assert manager.set_tui_model("modelo-sin-barra") is False


def test_set_tui_model_without_a_state_file_is_false(tmp_path):
    manager = build()
    manager.get_tui_model_state_path = lambda: tmp_path / "nada.json"

    assert manager.set_tui_model("p/m") is False


def test_set_tui_model_moves_the_model_to_the_front_and_keeps_its_variant(tmp_path):
    estado = tmp_path / "model.json"
    estado.write_text(
        json.dumps(
            {
                "recent": [
                    {"providerID": "p", "modelID": "viejo"},
                    {"providerID": "p", "modelID": "m"},
                    {"providerID": "otro", "modelID": "x"},
                ],
                "variant": {"p/m": "max"},
            }
        ),
        encoding="utf-8",
    )
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager.set_tui_model("p/m") is True

    datos = json.loads(estado.read_text(encoding="utf-8"))
    assert datos["recent"] == [
        {"providerID": "p", "modelID": "m"},
        {"providerID": "p", "modelID": "viejo"},
        {"providerID": "otro", "modelID": "x"},
    ]
    assert datos["variant"]["p/m"] == "max"


def test_set_tui_model_uses_default_variant_for_a_new_model(tmp_path):
    estado = tmp_path / "model.json"
    estado.write_text(json.dumps({"recent": "no-es-lista", "variant": []}), encoding="utf-8")
    manager = build()
    manager.get_tui_model_state_path = lambda: estado

    assert manager.set_tui_model("p/nuevo") is True

    datos = json.loads(estado.read_text(encoding="utf-8"))
    assert datos["recent"] == [{"providerID": "p", "modelID": "nuevo"}]
    assert datos["variant"] == {"p/nuevo": "default"}


def test_free_models_use_standalone_when_available(monkeypatch):
    manager = build()
    llamadas = []

    def fake_run(args, **kwargs):
        llamadas.append(list(args))
        if args == ["--help"]:
            return cli_result(stdout="uso: opencode [--standalone]")
        return cli_result(stdout="opencode/x-free")

    monkeypatch.setattr(manager, "_run_cli", fake_run)

    assert manager.list_free_models() == ["opencode/x-free"]
    assert llamadas == [["--help"], ["models", "--standalone"]]


# --- tokens y respaldos ---------------------------------------------------


def test_drop_token_snapshot_removes_the_snapshot_and_the_legacy_file(tmp_path):
    snapshot = tmp_path / "auth.dpapi"
    snapshot.write_text("datos", encoding="utf-8")
    legado = tmp_path / "auth.json"
    legado.write_text("{}", encoding="utf-8")
    manager = build()
    manager.get_token_snapshot_file = lambda: snapshot
    manager.get_token_snapshot_dir = lambda: tmp_path

    manager.drop_token_snapshot("rotacion")

    assert not snapshot.exists()
    assert not legado.exists()


def test_drop_token_snapshot_ignores_missing_files(tmp_path):
    manager = build()
    manager.get_token_snapshot_file = lambda: tmp_path / "no-existe"
    manager.get_token_snapshot_dir = lambda: tmp_path

    manager.drop_token_snapshot("rotacion")


def test_drop_token_snapshot_reports_files_that_cannot_be_removed(tmp_path):
    snapshot = tmp_path / "auth.dpapi"
    snapshot.mkdir()
    legado = tmp_path / "auth.json"
    legado.mkdir()
    manager = build()
    manager.get_token_snapshot_file = lambda: snapshot
    manager.get_token_snapshot_dir = lambda: tmp_path

    manager.drop_token_snapshot("rotacion")

    assert snapshot.is_dir()
    assert legado.is_dir()


def test_backup_auth_is_false_without_an_auth_file(tmp_path):
    manager = build()
    manager.get_auth_file = lambda: tmp_path / "no-existe" / "auth.json"

    assert manager.backup_auth() is False


def test_backup_auth_copies_the_file_under_a_timestamp(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": 1}', encoding="utf-8")
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.get_auth_backup_root = lambda: tmp_path / "backups"

    assert manager.backup_auth() is True

    copias = list((tmp_path / "backups").glob("*/auth.json"))
    assert len(copias) == 1
    assert copias[0].read_text(encoding="utf-8") == '{"token": 1}'


def test_backup_auth_keeps_the_original_when_the_copy_is_incomplete(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": 1}', encoding="utf-8")
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.get_auth_backup_root = lambda: tmp_path / "backups"

    def copia_corta(origen, destino, *args, **kwargs):
        destino.write_text("corto", encoding="utf-8")

    monkeypatch.setattr(opencode_module.shutil, "copy2", copia_corta)

    assert manager.backup_auth() is False
    assert auth.exists()


def test_backup_auth_reports_a_broken_backup_folder(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text("{}", encoding="utf-8")
    roto = tmp_path / "roto"
    roto.write_text("", encoding="utf-8")
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.get_auth_backup_root = lambda: roto / "backups"

    assert manager.backup_auth() is False


def test_clear_tokens_without_a_legacy_auth_file_only_drops_the_snapshot(tmp_path):
    manager = build()
    manager.get_auth_file = lambda: tmp_path / "no-existe" / "auth.json"
    motivos = []
    manager.drop_token_snapshot = motivos.append

    assert manager.clear_tokens("rotacion") is False
    assert motivos == ["rotacion"]


def test_clear_tokens_keeps_the_file_when_the_backup_fails(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text("{}", encoding="utf-8")
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.backup_auth = lambda: False

    assert manager.clear_tokens("rotacion") is False
    assert auth.exists()


def test_clear_tokens_removes_the_file_after_a_verified_backup(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text("{}", encoding="utf-8")
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.backup_auth = lambda: True
    motivos = []
    manager.drop_token_snapshot = motivos.append

    assert manager.clear_tokens("rotacion") is True
    assert not auth.exists()
    assert motivos == ["rotacion"]


def test_clear_tokens_reports_an_unremovable_file(tmp_path):
    auth = tmp_path / "auth.json"
    auth.mkdir()
    manager = build()
    manager.get_auth_file = lambda: auth
    manager.backup_auth = lambda: True
    manager.drop_token_snapshot = lambda reason: None

    assert manager.clear_tokens("rotacion") is False


# --- cache ----------------------------------------------------------------


def test_clear_cache_without_a_folder_is_ok(tmp_path):
    manager = build()
    manager.get_cache_folder = lambda: tmp_path / "no-existe"

    assert manager.clear_cache("reset") is True


def test_clear_cache_removes_files_and_folders(tmp_path):
    cache = tmp_path / "cache"
    (cache / "sub").mkdir(parents=True)
    (cache / "archivo.txt").write_text("x", encoding="utf-8")
    (cache / "sub" / "otro.txt").write_text("y", encoding="utf-8")
    manager = build()
    manager.get_cache_folder = lambda: cache

    assert manager.clear_cache("reset") is True
    assert not cache.exists()


def test_clear_cache_reports_what_is_still_in_use(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    bloqueado = cache / "bloqueado.txt"
    bloqueado.write_text("x", encoding="utf-8")
    manager = build()
    manager.get_cache_folder = lambda: cache
    original = Path.unlink

    def roto(self, *args, **kwargs):
        if self.name == "bloqueado.txt":
            raise PermissionError("en uso")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", roto)

    assert manager.clear_cache("reset") is False
    assert bloqueado.exists()


def test_clear_cache_reports_a_folder_that_cannot_be_removed(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    (cache / "sub").mkdir(parents=True)
    (cache / "sub" / "archivo.txt").write_text("x", encoding="utf-8")
    manager = build()
    manager.get_cache_folder = lambda: cache
    original = Path.rmdir

    def roto(self, *args, **kwargs):
        if self.name == "sub":
            raise PermissionError("en uso")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "rmdir", roto)

    assert manager.clear_cache("reset") is False
    assert (cache / "sub").exists()


def test_clear_cache_reports_an_unexpected_walk_error(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    manager = build()
    manager.get_cache_folder = lambda: cache
    monkeypatch.setattr(
        opencode_module.os, "walk",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("roto")),
    )

    assert manager.clear_cache("reset") is False


# --- deep reset -----------------------------------------------------------


def reset_manager(tmp_path, **config):
    manager = build(**config)
    manager.is_running = lambda: False
    manager.is_service_running = lambda: False
    manager.clear_tokens = lambda reason: True
    manager.clear_cache = lambda reason: True
    return manager


def test_deep_reset_without_previous_data_only_clears(tmp_path):
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: tmp_path / "no-data"
    manager.get_storage_folder = lambda: tmp_path / "no-data" / "storage"
    motivos = []
    manager.clear_tokens = motivos.append
    manager.clear_cache = motivos.append

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is True
    assert motivos == ["user action: Deep reset", "user action: Deep reset"]


def test_deep_reset_stops_the_tui_and_the_service(tmp_path):
    manager = reset_manager(tmp_path)
    paradas = []
    manager.is_running = lambda: True
    manager.is_service_running = lambda: True
    manager.stop = lambda force_all=False: paradas.append(("tui", force_all)) or True
    manager.stop_service = lambda: paradas.append(("servicio", None)) or True
    manager.get_data_folder = lambda: tmp_path / "no-data"
    manager.get_storage_folder = lambda: tmp_path / "no-data" / "storage"

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is True
    assert paradas == [("tui", True), ("servicio", None)]


def test_deep_reset_archives_the_database_and_storage(tmp_path):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    storage = datos / "storage"
    storage.mkdir()
    (storage / "sesion.json").write_text("{}", encoding="utf-8")
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: storage
    manager.get_credential_count = lambda: 2

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is True

    archivados = list((tmp_path / "archivo").glob("*"))
    assert len(archivados) == 1
    assert (archivados[0] / "opencode.db").read_text(encoding="utf-8") == "contenido"
    assert (archivados[0] / "storage" / "sesion.json").exists()
    assert not db.exists()
    assert not storage.exists()


def test_deep_reset_rolls_back_when_the_copy_is_incomplete(tmp_path, monkeypatch):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: datos / "no-storage"

    def copia_corta(origen, destino, *args, **kwargs):
        destino.write_text("corto", encoding="utf-8")

    monkeypatch.setattr(opencode_module.shutil, "copy2", copia_corta)

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is False
    assert db.exists()
    assert list((tmp_path / "archivo").glob("*")) == []


def test_deep_reset_rolls_back_when_storage_cannot_be_copied(tmp_path, monkeypatch):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    storage = datos / "storage"
    storage.mkdir()
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: storage
    monkeypatch.setattr(
        opencode_module.shutil, "copytree",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("lleno")),
    )

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is False
    assert db.exists()


def test_deep_reset_rolls_back_when_storage_copy_leaves_nothing(tmp_path, monkeypatch):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    storage = datos / "storage"
    storage.mkdir()
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: storage
    monkeypatch.setattr(opencode_module.shutil, "copytree", lambda *args, **kwargs: None)

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is False
    assert db.exists()
    assert list((tmp_path / "archivo").glob("*")) == []


def test_deep_reset_reports_a_database_that_cannot_be_removed(tmp_path, monkeypatch):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: datos / "no-storage"
    original = Path.unlink

    def roto(self, *args, **kwargs):
        raise PermissionError("en uso")

    monkeypatch.setattr(Path, "unlink", roto)

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is True
    assert db.exists()


def test_deep_reset_reports_storage_that_cannot_be_removed(tmp_path, monkeypatch):
    datos = tmp_path / "data"
    datos.mkdir()
    db = datos / "opencode.db"
    db.write_text("contenido", encoding="utf-8")
    storage = datos / "storage"
    storage.mkdir()
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: storage
    monkeypatch.setattr(
        opencode_module.shutil, "rmtree",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("en uso")),
    )

    assert manager.deep_reset(archive_root=tmp_path / "archivo") is True
    assert storage.exists()


def test_deep_reset_reports_a_broken_archive_root(tmp_path):
    datos = tmp_path / "data"
    datos.mkdir()
    (datos / "opencode.db").write_text("x", encoding="utf-8")
    manager = reset_manager(tmp_path)
    manager.get_data_folder = lambda: datos
    manager.get_storage_folder = lambda: datos / "no-storage"
    roto = tmp_path / "roto"
    roto.write_text("", encoding="utf-8")

    assert manager.deep_reset(archive_root=roto) is False
    assert (datos / "opencode.db").exists()


def test_deep_reset_uses_the_desktop_by_default(tmp_path):
    manager = reset_manager(tmp_path)
    manager._desktop_dir = lambda: tmp_path / "escritorio"
    manager.get_data_folder = lambda: tmp_path / "no-data"
    manager.get_storage_folder = lambda: tmp_path / "no-data" / "storage"

    assert manager.deep_reset() is True
    assert not (tmp_path / "escritorio").exists()


# --- restaurar y listar respaldos ----------------------------------------


def test_restore_auth_copies_the_backup(tmp_path):
    origen = tmp_path / "respaldo" / "auth.json"
    origen.parent.mkdir()
    origen.write_text('{"token": 2}', encoding="utf-8")
    destino = tmp_path / "data" / "auth.json"
    manager = build()
    manager.get_auth_file = lambda: destino

    assert manager.restore_auth(str(origen)) is True
    assert destino.read_text(encoding="utf-8") == '{"token": 2}'


def test_restore_auth_reports_a_missing_backup(tmp_path):
    manager = build()
    manager.get_auth_file = lambda: tmp_path / "auth.json"

    assert manager.restore_auth(str(tmp_path / "no-existe.json")) is False


def test_list_backups_orders_the_newest_first(tmp_path):
    raiz = tmp_path / "backups"
    for nombre in ("20240101_000000", "20250101_000000"):
        carpeta = raiz / nombre
        carpeta.mkdir(parents=True)
        (carpeta / "auth.json").write_text("{}", encoding="utf-8")
    manager = build()
    manager.get_auth_backup_root = lambda: raiz

    assert [Path(b).parent.name for b in manager.list_backups()] == [
        "20250101_000000",
        "20240101_000000",
    ]


def test_list_backups_without_a_folder_is_empty(tmp_path):
    manager = build()
    manager.get_auth_backup_root = lambda: tmp_path / "no-existe"

    assert manager.list_backups() == []





