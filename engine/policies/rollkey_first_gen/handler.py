"""首调世代：正文贴第一次成功进入解码的世代，后续世代只留痕。"""

from __future__ import annotations

from typing import Any

from engine.policies._rolling import apply_rolling

ARM = "rollkey_first_gen"


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return apply_rolling(bundle, "first")
