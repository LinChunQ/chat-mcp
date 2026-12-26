"""ChatMCP (语脉 MCP) — Multi-platform local chat & mail exporter and MCP bridge for AI."""

from .paths import StorageLayout, resolve_default_data_root
from .platforms import PLATFORM_REGISTRY, get_platform_spec, list_platforms

__all__ = [
    "APP_NAME",
    "APP_DISPLAY_NAME",
    "PLATFORM_REGISTRY",
    "StorageLayout",
    "get_platform_spec",
    "list_platforms",
    "resolve_default_data_root",
    "__version__",
]

APP_NAME = "ChatMCP"
APP_DISPLAY_NAME = "ChatMCP · 语脉 MCP"
__version__ = "0.2.0"
