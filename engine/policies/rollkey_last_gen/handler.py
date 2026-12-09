"""末调世代：正文贴最后一次离开解码前的世代，更早世代只留痕迹。"""

from __future__ import annotations

from typing import Any

from engine.policies._rolling import apply_rolling

ARM = "rollkey_last_gen"


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return apply_rolling(bundle, "last")
