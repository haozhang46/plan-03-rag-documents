"""Dual console + file logging so Promtail can ship host-run uvicorn logs to Loki."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FILE_HANDLER: RotatingFileHandler | None = None


def setup_logging() -> Path:
    """Attach a rotating file handler under repo `logs/backend.log` (or LOG_DIR).

    Safe to call more than once (e.g. after uvicorn reconfigures logging).
    """
    global _FILE_HANDLER
    repo_root = Path(__file__).resolve().parents[2]
    log_dir = Path(os.environ.get("LOG_DIR", repo_root / "logs"))
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "backend.log"

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    if _FILE_HANDLER is None:
        _FILE_HANDLER = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        _FILE_HANDLER.setFormatter(fmt)
        _FILE_HANDLER.setLevel(logging.INFO)

    for name in ("app", "uvicorn", "uvicorn.error", "uvicorn.access"):
        log = logging.getLogger(name)
        log.setLevel(logging.INFO)
        if _FILE_HANDLER not in log.handlers:
            log.addHandler(_FILE_HANDLER)

    return log_file
