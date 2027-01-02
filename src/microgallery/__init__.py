"""A photo gallery that fits into a box."""

from importlib.metadata import PackageNotFoundError, version

__appname__ = "microgallery"

try:
    __version__ = version(__appname__)
except PackageNotFoundError:
    __version__ = "0.0.0-dev"
