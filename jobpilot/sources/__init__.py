"""The source registry. To add a platform: write a module with an ADAPTER, then list it here and in config.Platform."""

from . import amazon, ashby, greenhouse, lever
from .base import Adapter

ADAPTERS: dict[str, Adapter] = {
    "greenhouse": greenhouse.ADAPTER,
    "lever": lever.ADAPTER,
    "ashby": ashby.ADAPTER,
    "amazon": amazon.ADAPTER,
}
