"""
Sistema de Logging

Um único handler de arquivo é compartilhado por todos os módulos. Antes cada
módulo chamava get_logger(__name__) e ganhava o seu próprio FileHandler para o
MESMO arquivo, o que multiplicava os handles abertos e embaralhava as escritas
de várias threads. Os dias antigos também nunca eram apagados: um launcher
aberto todos os dias acumulava um .log diário para sempre.
"""

import logging
import sys
import time
from datetime import datetime
from pathlib import Path

LOG_DIR = Path.home() / ".opencode-infinity-simple" / "logs"
LOG_KEEP_DAYS = 14

# Criados uma única vez por processo e reaproveitados por todos os loggers.
_shared_handlers = None


def _prune_old_logs(keep_days: int = LOG_KEEP_DAYS) -> None:
    """Apaga os .log mais velhos que keep_days; falha silenciosa."""
    cutoff = time.time() - keep_days * 86400
    try:
        for path in LOG_DIR.glob("*.log"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                continue
    except OSError:
        pass


def _build_handlers():
    """Handler de arquivo (DEBUG) + console (INFO), compartilhados."""
    global _shared_handlers
    if _shared_handlers is not None:
        return _shared_handlers

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    _prune_old_logs()

    log_file = LOG_DIR / f"{datetime.now().strftime('%Y%m%d')}.log"

    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))

    # Em Windows o stdout pode ser cp1252: nunca deixe um emoji derrubar o
    # processo por UnicodeEncodeError.
    stream = sys.stdout
    try:
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    console_handler = logging.StreamHandler(stream)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))

    _shared_handlers = (file_handler, console_handler)
    return _shared_handlers


def setup_logger(name: str = "opencode-infinity") -> logging.Logger:
    """Configura o logger de um módulo usando os handlers compartilhados."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    # Não propague para o root: evita linhas duplicadas se outra lib configurar
    # handlers globais (requests/urllib3, por exemplo).
    logger.propagate = False

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
    for handler in _build_handlers():
        logger.addHandler(handler)

    return logger


def get_logger(name: str = "opencode-infinity") -> logging.Logger:
    """Obtém logger configurado"""
    logger = logging.getLogger(name)
    if not logger.handlers:
        return setup_logger(name)
    return logger
