# -*- coding: utf-8 -*-
"""Shared pytest setup for the isolated test suite.

The suite must never touch the real ``~/.opencode-infinity-simple`` directory.
Some modules call ``utils.logger.get_logger`` at import time, and that creates
the log folder and opens a file handler. Redirecting ``LOG_DIR`` here, before
the test modules are imported, keeps even the collection step away from the
user's HOME.
"""

import atexit
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import utils.logger as logger_module  # noqa: E402  (depois do sys.path acima)

SESSION_LOG_DIR = Path(tempfile.mkdtemp(prefix="opencode-infinity-tests-"))
logger_module.LOG_DIR = SESSION_LOG_DIR
logger_module._shared_handlers = None
atexit.register(shutil.rmtree, SESSION_LOG_DIR, True)
