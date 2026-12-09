"""关键点对读：动态出现的标志串是否覆盖期望集合（跟随裁决世代）。"""

from __future__ import annotations

from engine.catalog import get_sample, load_expected
from engine.dynamic_trace import run_dynamic
from engine.policies._rolling import expected_for
from engine.policy_runtime import apply_to_bundle, surface_ready
from engine.present import lines_of, table, view


def compare_keypoints(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    expected = load_expected(sample_id)
    dyn = dynamic if dynamic is not None else run_dynamic(sample_id)
    got = list(dyn.get("keypoints") or [])
    want = list(expected.get("keypoints") or [])

    out = view("关键点对读", "", lines=[], table_data=table(["关键点", "结果"], []))
    out.update(
        {
            "sample_id": sample_id,
            "got": got,
            "want": want,
            "keypoints": got,
            "generations": list(dyn.get("generations") or []),
        }
    )
    if surface_ready()[0]:
        out = apply_to_bundle(out)

    # 裁决后按所选世代重新对读一次。
    gen = out.get("active_gen")
    _, want = expected_for(expected, gen)
    got = list(out.get("got") or [])
    missing = [k for k in want if k not in got]
    extra = [k for k in got if k not in want]
    gen_ok = bool(dyn.get("gen_consistent", True)) and bool(dyn.get("ok", True))
    ok = not missing and not extra and gen_ok
    out["want"] = want
    out["missing"] = missing
    out["extra"] = extra
    out["ok"] = ok

    rows = [[k, "命中" if k in got else "缺失"] for k in want]
    rows += [[k, "多余"] for k in extra]
    label = out.get("active_label") or out.get("active_arm")
    summary = (
        f"{meta['name']} 关键点对读：期望 {len(want)}，命中 {len(want) - len(missing)}，"
        f"缺失 {len(missing)}，多余 {len(extra)}"
    )
    if gen is not None:
        summary += f"；跟随第 {gen} 世代（{label}）"
    out["summary"] = summary
    out["title"] = "关键点对读"
    out["lines"] = lines_of(
        f"缺失：{'、'.join(missing) if missing else '无'}",
        f"多余：{'、'.join(extra) if extra else '无'}",
        *([f"裁决：{label}（{out.get('active_arm')}）"] if out.get("active_arm") else []),
    )
    out["table"] = table(["关键点", "结果"], rows or [["（无）", "-"]])
    return out
