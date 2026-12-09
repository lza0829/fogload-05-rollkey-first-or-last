"""滚动密钥裁决的共用逻辑。

一次运行里解码入口被多组密钥材料点中时，转储里会留下按调用次序排列的
世代记录（generations）。两档裁决只决定「正文贴哪一世代」：

- first：贴第一次成功进入解码并落地的世代；后续世代的内存片只留痕，不得改写正文。
- last：贴最后一次落地（离开解码前）的世代；更早世代只留痕迹。

整段只用一把钥的样本（没有多世代记录）不动正文，只登记裁决来源。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from engine.catalog import load_expected
from engine.dial_store import read_dial, topic

ARM_FIRST = "rollkey_first_gen"
ARM_LAST = "rollkey_last_gen"
MODE_ARM = {"first": ARM_FIRST, "last": ARM_LAST}


def arm_label(arm: str) -> str:
    labels = (topic().get("labels") or {})
    return labels.get(arm, arm)


def expected_for(expected: dict, gen: Any) -> tuple[str, List[str]]:
    """按世代取期望正文与关键点；没有世代表就退回样本级期望。"""
    gens = expected.get("generations") or {}
    if gen is not None and str(gen) in gens:
        g = gens[str(gen)] or {}
        return (g.get("payload_text") or "", list(g.get("keypoints") or []))
    return (expected.get("payload_text") or "", list(expected.get("keypoints") or []))


def _completed(gens: List[dict]) -> List[dict]:
    return [g for g in gens if g.get("payload")]


def selected_generation(gens: List[dict], mode: str) -> Optional[dict]:
    done = _completed(gens)
    if not done:
        return None
    return done[0] if mode == "first" else done[-1]


def _hex_text(hexstr: str) -> str:
    try:
        return bytes.fromhex(hexstr).decode("ascii", errors="replace")
    except Exception:
        return ""


def _check_slices(out: Dict[str, Any], chosen: Optional[dict], gens: List[dict]) -> None:
    """内存切片与所选世代正文的对外一致性。

    1) 完整世代都必须在切片里出现，不许停在旧世代；
    2) 所选世代的 decode 切片解出来必须就是最终正文，否则世代标记与正文打架。
    """
    slices = list(out.get("slices") or [])
    slice_gens = {s.get("gen") for s in slices if s.get("gen") is not None}
    done_gens = [g.get("gen") for g in _completed(gens)]
    problems: List[str] = []
    if done_gens:
        missing = [g for g in done_gens if g not in slice_gens]
        if missing:
            problems.append("切片停在旧世代，未覆盖世代：" + "、".join(str(g) for g in missing))
    if chosen is not None and chosen.get("gen") is not None:
        gen = chosen.get("gen")
        if gen not in slice_gens:
            problems.append(f"切片未覆盖所选世代 {gen}")
        decode = [s for s in slices if s.get("stage") == "decode" and s.get("gen") == gen]
        if not decode:
            problems.append(f"所选世代 {gen} 缺少 decode 切片")
        else:
            text = _hex_text(decode[-1].get("hex") or "")
            if text != (chosen.get("payload") or ""):
                problems.append(f"世代 {gen} 切片解出的正文与最终正文不一致")
    out["slice_gens"] = sorted(g for g in slice_gens if g is not None) or list(slice_gens)
    out["active_gen"] = chosen.get("gen") if chosen is not None else out.get("active_gen")
    out["gen_consistent"] = not problems
    if problems:
        out["gen_conflict"] = "；".join(problems)
        out["ok"] = False


def _recompute_recover(out: Dict[str, Any], dyn: dict) -> None:
    sid = out.get("sample_id")
    expected = load_expected(sid) if sid else {}
    gen = dyn.get("active_gen")
    want, _ = expected_for(expected, gen)
    got = dyn.get("payload") or ""
    out["got"] = got
    out["want"] = want
    out["ok"] = bool(got) and got == want
    out["active_gen"] = gen
    out["active_arm"] = dyn.get("active_arm")
    out["active_label"] = dyn.get("active_label")
    out["policy_applied"] = bool(dyn.get("policy_applied"))


def apply_rolling(bundle: Dict[str, Any], mode: str) -> Dict[str, Any]:
    arm = MODE_ARM[mode]
    out: Dict[str, Any] = dict(bundle)
    out["active_arm"] = arm
    out["active_label"] = arm_label(arm)
    out["policy_applied"] = True

    # 还原页：裁决作用在嵌套的动态迹上，再回算 got/want/ok。
    dyn = out.get("dynamic")
    if isinstance(dyn, dict) and "got" in out:
        out["dynamic"] = apply_rolling(dict(dyn), mode)
        _recompute_recover(out, out["dynamic"])
        return out

    gens = list(out.get("generations") or [])
    labeled = [g for g in gens if g.get("gen") is not None]
    if labeled:
        out["rolling"] = len(labeled) > 1
        chosen = selected_generation(labeled, mode)
        if chosen is not None:
            out["active_gen"] = chosen.get("gen")
            if "payload" in out:
                out["payload"] = chosen.get("payload") or ""
            if "keypoints" in out:
                out["keypoints"] = list(chosen.get("keypoints") or [])
            out["selected_generation"] = chosen
        # 关键点页跟着所选世代走。
        if out.get("keypoints"):
            out["got"] = list(out["keypoints"])
        if "slices" in out:
            _check_slices(out, chosen, labeled)
    else:
        # 单钥样本：一字不动。
        out["rolling"] = False
        out.setdefault("active_gen", None)
    return out


def dial_arm(default: str | None = None) -> str | None:
    return (read_dial().get("arm") or default)
