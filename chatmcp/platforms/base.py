"""Unified platform specification and adapter protocol for ChatMCP.

Every messaging or mail platform integrated into ChatMCP lives in its own
dedicated subpackage under ``chatmcp/platforms/<platform_id>/`` and stores its
runtime data and exports in dedicated per-platform directories:

  - Source code:     ``chatmcp/platforms/<platform_id>/``
  - Local cache/DB:  ``<data_root>/platforms/<platform_id>/``
  - Export outputs:  ``<data_root>/exports/<platform_id>/``
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol, runtime_checkable


@dataclass(frozen=True)
class PlatformSpec:
    """Declarative metadata describing a supported or planned ChatMCP platform."""

    id: str
    name: str
    display_name: str
    category: str  # "im" | "mail"
    status: str  # "available" | "planned"
    export_formats: tuple[str, ...] = ()
    mcp_tool_prefix: str = ""
    description: str = ""

    def to_dict(self, data_dir: Optional[Path] = None, export_dir: Optional[Path] = None) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "display_name": self.display_name,
            "category": self.category,
            "status": self.status,
            "export_formats": list(self.export_formats),
            "mcp_tool_prefix": self.mcp_tool_prefix,
            "description": self.description,
        }
        if data_dir is not None:
            out["data_dir"] = str(data_dir)
        if export_dir is not None:
            out["export_dir"] = str(export_dir)
        return out


@dataclass
class ExportResult:
    """Standardized result returned by any platform exporter."""

    platform: str
    format: str
    output_path: str
    message_count: int = 0
    attachment_count: int = 0
    image_count: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "format": self.format,
            "output_path": self.output_path,
            "message_count": self.message_count,
            "attachment_count": self.attachment_count,
            "image_count": self.image_count,
            **self.extra,
        }


@runtime_checkable
class PlatformAdapter(Protocol):
    """Minimal contract implemented by each platform manager added to ChatMCP."""

    spec: PlatformSpec

    def get_status(self) -> dict[str, Any]:
        """Return account/readiness status for UI and ``comm_status`` MCP tool."""
        ...
