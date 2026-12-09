"""荷载还原：从动态迹拼出正文，按裁决世代对读期望。"""

from __future__ import annotations

from engine.catalog import get_sample, load_expected
from engine.dynamic_trace import run_dynamic
from engine.present import lines_of, table, view
from engine.policy_runtime import apply_to_bundle, surface_ready


def _render(out: dict, meta: dict) -> None:
    got = out.get("got") or ""
    want = out.get("want") or ""
    chosen = out.get("selected_generation")
    label = out.get("active_label") or out.get("active_arm")
    summary = (
        f"{meta['name']} 荷载还原{'一致' if out.get('ok') else '不一致'}；"
        f"得到长度 {len(got)}，期望长度 {len(want)}"
    )
    if chosen is not None and chosen.get("gen") is not None:
        summary += f"；正文贴第 {chosen.get('gen')} 世代（{label}）"
    lines = [
        f"还原正文：{got or '（空）'}",
        f"期望正文：{want or '（空）'}",
        f"正文来源：动态调试迹中{'所选世代' if chosen is not None else '的 PAYLOAD 行'}",
    ]
    if out.get("active_arm"):
        lines.append(f"裁决：{label}（{out.get('active_arm')}）")
    rows = [
        ["样本", meta["name"]],
        ["是否一致", "是" if out.get("ok") else "否"],
        ["动态阶段数", str(len((out.get("dynamic") or {}).get("events") or []))],
    ]
    if chosen is not None and chosen.get("gen") is not None:
        rows.append(["所选世代", f"第 {chosen.get('gen')} 世代"])
    out["title"] = "荷载还原"
    out["summary"] = summary
    out["lines"] = lines_of(*lines)
    out["table"] = table(["项", "内容"], rows)


def recover(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    expected = load_expected(sample_id)
    dyn = dynamic if dynamic is not None else run_dynamic(sample_id)
    got = (dyn.get("payload") or "").strip()
    want = (expected.get("payload_text") or "").strip()
    match = bool(got) and got == want

    out = view("荷载还原", "", lines=[], table_data=table(["项", "内容"], []))
    out.update(
        {
            "ok": match,
            "sample_id": sample_id,
            "got": got,
            "want": want,
            "dynamic": dyn,
            "policy_applied": False,
            "active_arm": None,
        }
    )
    if surface_ready()[0]:
        out = apply_to_bundle(out)
    _render(out, meta)
    return out
