"""内存切片：展示动态迹里各阶段十六进制片，并按裁决标注世代。"""

from __future__ import annotations

from pathlib import Path

from engine.catalog import get_sample
from engine.dynamic_trace import run_dynamic
from engine.policy_runtime import apply_to_bundle, surface_ready
from engine.present import lines_of, table, view


def _read_slices(dynamic: dict) -> list[dict]:
    slices = list(dynamic.get("slices") or [])
    if slices:
        return slices
    rows = []
    trace_path = dynamic.get("trace_path")
    if trace_path and Path(trace_path).is_file():
        for line in Path(trace_path).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("EVENT "):
                parts = dict(p.split("=", 1) for p in line[6:].split() if "=" in p)
                rows.append({"stage": parts.get("stage", "-"),
                             "gen": int(parts["gen"]) if parts.get("gen") else None})
            elif line.startswith("HEX ") and rows:
                rows[-1]["hex"] = line[4:].strip()
    return rows


def slices_for(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    dyn = dynamic if dynamic is not None else run_dynamic(sample_id)
    slices = _read_slices(dyn)

    # 交给裁决面选世代，再渲染；世代标记必须与最终正文对齐。
    base_ok = bool(dyn.get("ok", True))
    bundle = view("内存切片", "", lines=[])
    bundle.update(
        {
            "sample_id": sample_id,
            "slices": slices,
            "generations": list(dyn.get("generations") or []),
            "ok": base_ok,
        }
    )
    bundle["dynamic"] = dyn
    if surface_ready()[0]:
        bundle = apply_to_bundle(bundle)

    rows = []
    for s in slices:
        hx = s.get("hex") or ""
        preview = " ".join(hx[i : i + 2] for i in range(0, min(len(hx), 32), 2))
        if len(hx) > 32:
            preview += " …"
        gen = s.get("gen")
        rows.append([s.get("stage", "-"), "-" if gen is None else str(gen), str(len(hx) // 2), preview])

    active_gen = bundle.get("active_gen")
    label = bundle.get("active_label") or bundle.get("active_arm")
    summary = f"{meta['name']} 共整理 {len(rows)} 片内存摘录"
    if active_gen is not None:
        summary += f"；正文贴第 {active_gen} 世代（{label}）"
    lines = [
        "切片来自动态转储，按调用次序排列。",
        f"运行编号 {dyn.get('run_id') or '-'}",
    ]
    if bundle.get("gen_conflict"):
        lines.append("世代冲突：" + bundle["gen_conflict"])
    out = view(
        "内存切片",
        summary,
        lines=lines_of(*lines),
        table_data=table(["阶段", "世代", "字节数", "十六进制摘录"], rows or [["（无）", "-", "0", "-"]]),
    )
    out.update(
        {
            "sample_id": sample_id,
            "slice_count": len(rows),
            "slice_gens": bundle.get("slice_gens"),
            "active_gen": active_gen,
            "active_arm": bundle.get("active_arm"),
            "active_label": label,
            "gen_consistent": bundle.get("gen_consistent", True),
            "ok": bundle.get("ok", True),
        }
    )
    if bundle.get("gen_conflict"):
        out["gen_conflict"] = bundle["gen_conflict"]
    return out
