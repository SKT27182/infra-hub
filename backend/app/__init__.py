"""Infra Hub backend."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("infra-hub-backend")
except PackageNotFoundError:  # not installed (e.g. running from a bare checkout)
    __version__ = "0.0.0"
