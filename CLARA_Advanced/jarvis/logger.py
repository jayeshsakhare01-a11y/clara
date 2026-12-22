"""Writes activity to logs/jarvis.log so errors can be checked later."""
import logging

from .config import Config


def setup_logger(config: Config) -> logging.Logger:
    config.log_file.parent.mkdir(exist_ok=True)
    logger = logging.getLogger("jarvis")
    logger.setLevel(getattr(logging, config.log_level, logging.INFO))
    if not logger.handlers:
        handler = logging.FileHandler(config.log_file, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )
        logger.addHandler(handler)
    return logger
