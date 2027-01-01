from __future__ import annotations

from typing import Any
import inspect

# Standard logging: kept on purpose. set_logging configures the root handlers
# for code that still logs through the standard module, and its
# InterceptHandler and PropagateHandler bridge records between the two.
import logging
import os
import sys

from loguru import logger


def set_logging(cfg: dict[str, Any]) -> dict[str, Any]:
    log_level = ((cfg.get("default") or {}).get("log_level") or "INFO").upper()
    logNumericLevel = getattr(logging, log_level)

    if not isinstance(logNumericLevel, int):
        raise ValueError("Invalid log level: {}".format(log_level))

    # Embed/no-file mode: when Analysis.log_to_file is False, log only to stdout
    # and create NO logs/ directory and NO .log file. Default True -> today's
    # forced-file behavior is unchanged (workspace-hub#3297).
    log_to_file = cfg["Analysis"].get("log_to_file", True)

    # Remove all handlers associated with the root logger object.
    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)

    # Forward in one direction only. Loguru owns the sole file handle.
    loguru_handlers = [
        {
            "sink": sys.stdout,
            "format": "{time} - {name} - {level} - {message}",
            "level": log_level,
        }
    ]
    if log_to_file:
        os.makedirs(cfg["Analysis"]["log_folder"], exist_ok=True)
        logfilename = os.path.join(
            cfg["Analysis"]["log_folder"], cfg["Analysis"]["file_name"] + ".log"
        )
        loguru_handlers.append(
            {"sink": logfilename, "mode": "w", "serialize": True, "level": log_level}
        )

    logger.configure(handlers=loguru_handlers)
    logging.basicConfig(level=logNumericLevel, handlers=[InterceptHandler()], force=True)
    logging.info("Logging started successfully ...")

    return cfg


class InterceptHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        # Get corresponding Loguru level if it exists.
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # Find caller from where originated the logged message.
        frame, depth = inspect.currentframe(), 0
        while frame:
            filename = frame.f_code.co_filename
            is_logging = filename == logging.__file__
            is_frozen = "importlib" in filename and "_bootstrap" in filename
            if depth > 0 and not (is_logging or is_frozen):
                break
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(
            level, record.getMessage()
        )


class PropagateHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        logging.getLogger(record.name).handle(record)
