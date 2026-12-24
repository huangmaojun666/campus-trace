"""Scoped service configuration for integration runs."""
from contextlib import contextmanager
import os


@contextmanager
def environment(**values):
    previous = {key: os.getenv(key) for key in values}
    try:
        os.environ.update(values)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
