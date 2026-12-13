# -*- coding: utf-8 -*-
"""Isolated checks for ``core.config`` and ``utils.logger``.

Both modules write under ``~/.opencode-infinity-simple``. Every case here
redirects that directory to ``tmp_path`` so the suite never reads, rewrites or
deletes the real user configuration and logs.
"""

import json
import logging
import os
import time
from datetime import datetime

import pytest

import utils.logger as logger_module
from core.config import Config


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    """Point ``Config`` at a throwaway HOME and return the config file."""
    monkeypatch.setattr("core.config.Path.home", classmethod(lambda cls: tmp_path))
    return tmp_path / ".opencode-infinity-simple" / "config.json"


LOGGER_NAMES = ("test-alpha", "test-beta")


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    """Point the shared logger at a throwaway directory and clean it up."""
    directory = tmp_path / "logs"
    monkeypatch.setattr(logger_module, "LOG_DIR", directory)
    monkeypatch.setattr(logger_module, "_shared_handlers", None)

    def drop_handlers():
        for name in LOGGER_NAMES:
            log = logging.getLogger(name)
            for handler in log.handlers[:]:
                log.removeHandler(handler)

    # O plugin de logging do pytest também anexa handlers ao logger durante o
    # teste; some com eles para não confundir as asserções.
    drop_handlers()
    try:
        yield directory
    finally:
        for handler in logger_module._shared_handlers or ():
            handler.close()
        drop_handlers()
        logger_module._shared_handlers = None


def test_fresh_install_writes_the_defaults(config_home):
    config = Config()

    assert config_home.exists()
    assert json.loads(config_home.read_text(encoding="utf-8")) == Config.DEFAULT_CONFIG
    assert config.get("connection_method") == "WARP"


def test_missing_keys_are_merged_from_the_defaults(config_home):
    config_home.parent.mkdir(parents=True)
    config_home.write_text(json.dumps({"connection_method": "Direct"}), encoding="utf-8")

    config = Config()

    assert config.get("connection_method") == "Direct"
    assert config.get("hunt_max") == Config.DEFAULT_CONFIG["hunt_max"]


def test_legacy_timeouts_and_anti_loop_keys_are_migrated(config_home):
    config_home.parent.mkdir(parents=True)
    config_home.write_text(
        json.dumps(
            {
                "resume_timeout": 180,
                "probe_timeout": 120,
                "max_rotations_per_window": 5,
                "rotation_window_minutes": 30,
            }
        ),
        encoding="utf-8",
    )

    config = Config()

    assert config.get("resume_timeout") == Config.DEFAULT_CONFIG["resume_timeout"]
    assert config.get("probe_timeout") == Config.DEFAULT_CONFIG["probe_timeout"]
    assert "max_rotations_per_window" not in config.config
    assert "rotation_window_minutes" not in config.config

    # A migração precisa ser persistida, senão roda de novo a cada abertura.
    saved = json.loads(config_home.read_text(encoding="utf-8"))
    assert saved["resume_timeout"] == Config.DEFAULT_CONFIG["resume_timeout"]
    assert "max_rotations_per_window" not in saved


def test_broken_file_is_replaced_by_the_defaults(config_home):
    config_home.parent.mkdir(parents=True)
    config_home.write_text("{ isto nao e json", encoding="utf-8")

    config = Config()

    assert config.config == Config.DEFAULT_CONFIG
    assert json.loads(config_home.read_text(encoding="utf-8")) == Config.DEFAULT_CONFIG


def test_set_persists_for_the_next_instance(config_home):
    Config().set("hunt_max", 4)

    assert Config().get("hunt_max") == 4


def test_default_mutable_values_are_not_shared(config_home):
    first = Config()
    first.config["model_candidates"].append("provider/model")

    assert Config().config["model_candidates"] == []
    assert Config.DEFAULT_CONFIG["model_candidates"] == []


def test_reset_restores_and_saves_the_defaults(config_home):
    config = Config()
    config.set("auto_rotate", False)

    config.reset()

    assert config.config == Config.DEFAULT_CONFIG
    assert json.loads(config_home.read_text(encoding="utf-8")) == Config.DEFAULT_CONFIG


def test_a_config_that_cannot_be_written_is_reported(config_home, tmp_path, capsys):
    config = Config()
    config.config_file = tmp_path

    config.save()

    assert "Erro ao salvar config" in capsys.readouterr().out


def test_get_logger_does_not_duplicate_file_handlers(log_dir):
    first = logger_module.get_logger("test-alpha")
    logger_module.get_logger("test-alpha")
    second = logger_module.get_logger("test-alpha")

    assert first is second
    assert len(list(log_dir.glob("*.log"))) == 1
    file_handlers = [h for h in first.handlers if isinstance(h, logging.FileHandler)]
    assert len(file_handlers) == 1


def test_loggers_of_different_modules_share_the_handlers(log_dir):
    alpha = logger_module.setup_logger("test-alpha")
    beta = logger_module.setup_logger("test-beta")

    shared = list(logger_module._shared_handlers)
    assert len(shared) == 2
    assert all(any(h is s for s in shared) for h in alpha.handlers)
    assert all(any(h is s for s in shared) for h in beta.handlers)
    assert alpha.propagate is False


def test_file_handler_keeps_debug_and_console_keeps_info(log_dir):
    log = logger_module.setup_logger("test-alpha")
    log.debug("linha de depuracao")
    log.info("linha informativa")

    for handler in log.handlers:
        handler.flush()

    console = [
        h
        for h in log.handlers
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
    ][0]
    assert console.level == logging.INFO

    log_file = log_dir / f"{datetime.now().strftime('%Y%m%d')}.log"
    conteudo = log_file.read_text(encoding="utf-8")
    assert "linha de depuracao" in conteudo
    assert "linha informativa" in conteudo


def test_old_logs_are_pruned_and_recent_ones_kept(log_dir):
    log_dir.mkdir(parents=True)
    old = log_dir / "20200101.log"
    recent = log_dir / "20200102.log"
    old.write_text("velho", encoding="utf-8")
    recent.write_text("novo", encoding="utf-8")

    cutoff = time.time() - (logger_module.LOG_KEEP_DAYS + 1) * 86400
    os.utime(old, (cutoff, cutoff))

    logger_module._prune_old_logs()

    assert not old.exists()
    assert recent.exists()


def test_prune_tolerates_a_missing_directory(log_dir):
    logger_module._prune_old_logs()

    assert not log_dir.exists()


def test_prune_skips_a_log_that_cannot_be_deleted(log_dir):
    log_dir.mkdir(parents=True)
    viejo = log_dir / "20200101.log"
    viejo.mkdir()
    cutoff = time.time() - (logger_module.LOG_KEEP_DAYS + 1) * 86400
    os.utime(viejo, (cutoff, cutoff))

    logger_module._prune_old_logs()

    assert viejo.is_dir()


def test_prune_survives_a_directory_that_cannot_be_listed(log_dir, monkeypatch):
    class SinAcceso:
        def glob(self, pattern):
            raise OSError("sin permiso")

    monkeypatch.setattr(logger_module, "LOG_DIR", SinAcceso())

    logger_module._prune_old_logs()


def test_a_console_that_cannot_be_reconfigured_does_not_break_the_logger(log_dir, monkeypatch):
    class Sordo:
        def reconfigure(self, **kwargs):
            raise RuntimeError("sin consola")

        def write(self, text):
            pass

        def flush(self):
            pass

    sordo = Sordo()
    monkeypatch.setattr(logger_module.sys, "stdout", sordo)

    file_handler, console_handler = logger_module._build_handlers()

    assert console_handler.stream is sordo
    assert file_handler.stream is not None
