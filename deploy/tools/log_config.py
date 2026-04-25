#!/usr/bin/env python3
"""
Shared logging configuration for all OpenClaw heartbeat scripts.
Install path: ~/.openclaw/tools/log_config.py

Usage:
    from log_config import setup_logging
    _log = setup_logging("momentum")
    _log.info("EOD scan started for %d stocks", len(watchlist))
"""
import logging
import logging.handlers
import pathlib


def setup_logging(name: str, level: int = logging.INFO) -> logging.Logger:
    """
    Create a named logger with rotating file + stderr handlers.

    Args:
        name:  Short agent name (e.g. "momentum", "risk", "reviewer").
               Log file will be ~/.openclaw/logs/{name}.log
        level: Logging level (default INFO).

    Returns:
        Configured Logger instance.
    """
    log_dir = pathlib.Path.home() / ".openclaw" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    if logger.handlers:
        return logger  # already configured (e.g. imported multiple times)

    logger.setLevel(level)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")

    fh = logging.handlers.RotatingFileHandler(
        log_dir / f"{name}.log",
        maxBytes=10_000_000,  # 10 MB per file
        backupCount=5,
    )
    fh.setFormatter(fmt)

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)

    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger
