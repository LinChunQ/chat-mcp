"""Platform registry for ChatMCP.

Each platform has an isolated package under ``chatmcp/platforms/<id>/`` and
isolated runtime directories under ``<data_root>/platforms/<id>/`` and
``<data_root>/exports/<id>/``.
"""

from __future__ import annotations

from typing import Optional

from .base import ExportResult, PlatformAdapter, PlatformSpec
from .dingtalk import PLATFORM_SPEC as DINGTALK_SPEC
from .feishu import PLATFORM_SPEC as FEISHU_SPEC
from .gmail import PLATFORM_SPEC as GMAIL_SPEC
from .mail import PLATFORM_SPEC as MAIL_SPEC
from .qq import PLATFORM_SPEC as QQ_SPEC
from .wechat import PLATFORM_SPEC as WECHAT_SPEC
from .wecom import PLATFORM_SPEC as WECOM_SPEC

PLATFORM_REGISTRY: dict[str, PlatformSpec] = {
    spec.id: spec
    for spec in (
        WECOM_SPEC,
        DINGTALK_SPEC,
        MAIL_SPEC,
        GMAIL_SPEC,
        FEISHU_SPEC,
        WECHAT_SPEC,
        QQ_SPEC,
    )
}


def get_platform_spec(platform_id: str) -> Optional[PlatformSpec]:
    return PLATFORM_REGISTRY.get(platform_id.strip().lower())


def list_platforms(include_planned: bool = True) -> list[PlatformSpec]:
    specs = list(PLATFORM_REGISTRY.values())
    if not include_planned:
        return [s for s in specs if s.status == "available"]
    return specs


__all__ = [
    "ExportResult",
    "PlatformAdapter",
    "PlatformSpec",
    "PLATFORM_REGISTRY",
    "get_platform_spec",
    "list_platforms",
]
