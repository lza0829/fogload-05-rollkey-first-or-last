"""动态调试迹：拉起样本并收集解码阶段事件（可挂 GDB 摘要）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import List

from engine.catalog import binary_path, get_sample
from engine.paths import RUNS_DIR
from engine.present import lines_of, table, view


def generations_complete(generations: List[dict], slices: List[dict]) -> bool:
    """过程不崩的判据：每个落地的世代都得有对应 decode 切片，退出阶段也得到场。"""
    done = [g for g in generations if g.get("payload") and g.get("gen") is not None]
    if not done:
        return bool(generations)  # 单钥样本不在这里校验
    decode_gens = {s.get("gen") for s in slices if s.get("stage") == "decode"}
    if any(g["gen"] not in decode_gens for g in done):
        return False
    return any(s.get("stage") == "exit_decode" for s in slices)


def _try_gdb_summary(binary: Path, trace_file: Path) -> List[str]:
    gdb = shutil.which("gdb")
    if not gdb:
        return ["本机未找到 gdb，本轮仅用运行时转储迹。"]
    # 轻量：只确认能附加符号，不阻塞主路径
    try:
        proc = subprocess.run(
            [gdb, "-batch", "-ex", "file " + str(binary), "-ex", "info functions decode"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        snippet = (proc.stdout or proc.stderr or "").strip().splitlines()[:6]
        return ["gdb 符号摘要："] + (snippet or ["（无额外输出）"])
    except Exception as exc:  # noqa: BLE001
        return [f"gdb 试探未完成：{exc}"]


def run_dynamic(sample_id: str) -> dict:
    meta = get_sample(sample_id)
    binary = binary_path(sample_id)
    if not binary.is_file():
        return view("动态调试迹", f"{meta['name']} 二进制缺失。", lines=["请先编译样本"])

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:10]
    trace_path = RUNS_DIR / f"{sample_id}-{run_id}.trace"
    if trace_path.exists():
        trace_path.unlink()

    env = os.environ.copy()
    env["FOGLOAD_DUMP"] = "1"
    env["FOGLOAD_TRACE"] = str(trace_path)

    started = time.time()
    proc = subprocess.run(
        [str(binary)],
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    elapsed_ms = round((time.time() - started) * 1000, 2)

    events: List[str] = []
    hex_rows = []
    slices: List[dict] = []
    payload = ""
    keypoints: List[str] = []
    generations: List[dict] = []
    order_events: List[int] = []

    def _vf(kv: List[str]) -> dict:
        return {p.split("=", 1)[0]: p.split("=", 1)[1] for p in kv if "=" in p}

    if trace_path.is_file():
        for line in trace_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("EVENT "):
                body = line[6:]
                events.append(body)
                parts = _vf(body.split())
                gen = parts.get("gen")
                stage = parts.get("stage", "-")
                if gen and gen != "0" and int(gen) not in order_events:
                    order_events.append(int(gen))
                slices.append({"stage": stage, "gen": int(gen) if gen else None})
            elif line.startswith("HEX "):
                hx = line[4:].strip()
                hex_rows.append([events[-1] if events else "-", hx[:48] + ("…" if len(hx) > 48 else "")])
                if slices:
                    slices[-1]["hex"] = hx
            elif line.startswith("PAYLOAD_GEN "):
                body = line[len("PAYLOAD_GEN "):]
                gen_s, _, text = body.partition(" ")
                generations.append({"gen": int(gen_s), "payload": text, "keypoints": []})
            elif line.startswith("KEYPOINT_GEN "):
                body = line[len("KEYPOINT_GEN "):]
                gen_s, _, text = body.partition(" ")
                for g in generations:
                    if g["gen"] == int(gen_s):
                        g["keypoints"].append(text)
                        break
            elif line.startswith("PAYLOAD "):
                payload = line[8:]
            elif line.startswith("KEYPOINT "):
                keypoints.append(line[9:])

    # 未标世代的单钥转储：补一个世代 0，方便下游统一走世代选择，且不影响正文。
    if not generations:
        generations = [{"gen": None, "payload": payload, "keypoints": list(keypoints)}]
    # 用进入次序排序，正文最后一行为准的记录保持原样。
    for g in generations:
        g.setdefault("seq", order_events.index(g["gen"]) if g["gen"] in order_events else None)

    gdb_lines = _try_gdb_summary(binary, trace_path)
    ok = proc.returncode == 0 and bool(payload) and generations_complete(generations, slices)

    summary = (
        f"{meta['name']} 动态跑完，退出码 {proc.returncode}，耗时 {elapsed_ms} ms；"
        f"捕获阶段 {len(events)} 个；荷载{'已出现' if payload else '未出现'}"
    )
    out = view(
        "动态调试迹",
        summary,
        lines=lines_of(
            f"运行编号 {run_id}",
            f"标准输出：{(proc.stdout or '').strip() or '（空）'}",
            *gdb_lines,
            f"关键点动态出现：{'、'.join(keypoints) if keypoints else '无'}",
        ),
        table_data=table(["阶段", "内存片十六进制摘录"], hex_rows or [["（无）", "-"]]),
    )
    out.update(
        {
            "ok": ok,
            "sample_id": sample_id,
            "run_id": run_id,
            "trace_path": str(trace_path),
            "payload": payload,
            "keypoints": keypoints,
            "events": events,
            "elapsed_ms": elapsed_ms,
            "generations": generations,
            "slices": slices,
        }
    )
    return out
