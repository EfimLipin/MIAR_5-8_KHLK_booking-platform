import logging
import logging.config
import os


def configure_logging(service_name: str) -> None:
    """
    Настройка структурированного JSON-логирования.

    Все сообщения направляются в stdout,
    чтобы Docker мог собирать их через docker logs.
    """

    level = os.getenv("LOG_LEVEL", "INFO").upper()

    allowed_levels = {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL"
    }

    if level not in allowed_levels:
        level = "INFO"

    config = {
        "version": 1,

        "disable_existing_loggers": False,

        "formatters": {
            "json": {
                "()": "pythonjsonlogger.json.JsonFormatter",

                "fmt": (
                    "%(asctime)s "
                    "%(levelname)s "
                    "%(name)s "
                    "%(message)s "
                    "%(exc_info)s"
                ),

                "datefmt": "%Y-%m-%dT%H:%M:%S%z",

                "static_fields": {
                    "service": service_name
                },

                "rename_fields": {
                    "asctime": "timestamp",
                    "levelname": "level"
                }
            }
        },

        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": level,
                "formatter": "json",
                "stream": "ext://sys.stdout"
            }
        },

        "root": {
            "level": level,
            "handlers": ["console"]
        },

        "loggers": {

            "uvicorn": {
                "level": level,
                "handlers": ["console"],
                "propagate": False
            },

            "uvicorn.error": {
                "level": level,
                "handlers": ["console"],
                "propagate": False
            },

            "uvicorn.access": {
                "level": level,
                "handlers": ["console"],
                "propagate": False
            }
        }
    }

    logging.config.dictConfig(config)