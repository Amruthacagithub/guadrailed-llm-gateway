"""
Structured JSON logging setup.

We use python-json-logger so every log line is a single JSON object --
this makes the gateway's logs directly ingestible by CloudWatch, Loki,
Datadog, etc. without a separate parsing layer.
"""
import logging
import sys

from pythonjsonlogger import jsonlogger

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging(level: int = logging.INFO) -> None:
    """Configure the root logger to emit structured JSON to stdout.

    Idempotent -- safe to call multiple times (e.g. once from main.py,
    once from a test fixture) without duplicating handlers.
    """
    root = logging.getLogger()
    root.setLevel(level)


    if any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        return

    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(_LOG_FORMAT, rename_fields={"levelname": "level"})
    handler.setFormatter(formatter)
    root.addHandler(handler)

    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Convenience wrapper so call sites don't need to import `logging` too."""
    return logging.getLogger(name)
