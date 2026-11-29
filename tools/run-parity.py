#!/usr/bin/env python3
"""运行时三方对照：同一份语料跑宿主 run、自举 run、自举 run-llvm，比输出与首条诊断码。

WHY THIS EXISTS
---------------
解释通道缺什么一直是撞出来的。执行表只记自举 `run` 一条腿的结论，宿主那条腿与原生那条腿都不在场，
于是「两边给不同答案」这种最该先发现的事，反而要等人手跑才知道。

WHAT IT COMPARES
    成功：三腿标准输出逐字节相同
    失败：首条错误码相同，且标准输出里的程序输出相同（措辞不参与比较，两侧文案各写各的）

归因只认错误域 E0–E6：E7 是警告，语义提醒先于运行结果出现，拿它当归因会把整行记到别处去。

WHAT IT WRITES
    tests/parity/runtime.tsv               每个示例三腿结论与差异归因
人工来源（不生成，只读）：
    tests/parity/runtime-disposition.tsv   每个示例的去向；一致写「通过」，分叉写去向与理由

用法：python3 tools/run-parity.py [--check]
    --check  只校盘上表与处置表自洽，不重跑（几分钟的跑腿进不了每次提交）
"""

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = Path(os.environ.get("PINI_SEED_ROOT") or ROOT / ".seed" / "pini-swift")
OUT = ROOT / "tests" / "parity"
EXAMPLES = SEED / "examples"
DISPOSITION = OUT / "runtime-disposition.tsv"
TABLE = OUT / "runtime.tsv"
TIMEOUT = 120

DIAG = re.compile(r"\[(E[0-6]-[0-9]{3})\]")
ACTIONS = ("通过", "补齐", "随执行线", "保留差异")


def fail(message):
    print(f" 行不通  [三方对照] {message}", file=sys.stderr)


def bootstrap_binary():
    path = Path(os.environ.get("PINI_BOOTSTRAP_BIN") or (ROOT / ".build" / "release" / "bin" / "pini"))
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺自举产物 {path}；先 bash tools/build.sh")
        sys.exit(2)
    return path


def host_binary():
    path = Path(os.environ.get("PINI_HOST_BIN") or (SEED / ".build" / "release" / "pini"))
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺宿主产物 {path}；先跑 tools/seed.sh 取种")
        sys.exit(2)
    return path


def entries():
    """取样面与执行表同一条规则：单文件 `.pini` 与带清单的目录，排除产物目录。"""
    found = []
    for path in sorted(EXAMPLES.iterdir()):
        if path.name in ("golden", "README.md", "gate-baseline.tsv"):
            continue
        if path.is_file() and path.suffix == ".pini":
            found.append((path.stem, path, "单文件"))
        elif path.is_dir() and (path / "pini.toml").is_file():
            found.append((path.name, path, "目录"))
    return found


def observe(binary, mode, path):
    """跑一条腿：成功看输出，失败看诊断码；超时单列，不混进失败。"""
    started = time.monotonic()
    try:
        done = subprocess.run(
            [str(binary), mode, str(path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
        status, text = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        return {"state": "timeout", "code": "", "body": "", "secs": TIMEOUT}
    hit = DIAG.search(text)
    code = hit.group(1) if hit else ""
    body = "\n".join(line for line in done.stdout.splitlines() if not DIAG.search(line)).strip()
    return {
        "state": "ok" if status == 0 else "fail",
        "code": code,
        "body": body,
        "secs": round(time.monotonic() - started, 2),
    }


def agree(one, other):
    """一致的判据：结论相同；成功比全文，失败比码与诊断行之前的输出。"""
    if one["state"] != other["state"]:
        return False
    if one["state"] == "ok":
        return one["body"] == other["body"]
    if one["state"] == "timeout":
        return True
    return one["code"] == other["code"] and one["body"] == other["body"]


def cell(one):
    if one["state"] == "ok":
        return "ok"
    if one["state"] == "timeout":
        return "timeout"
    return f"fail:{one['code']}" if one["code"] else "fail"


def ledger():
    """处置表：程序 → (处置, 说明)。缺表即按空表处理，由生成阶段报缺行。"""
    if not DISPOSITION.is_file():
        return {}
    rows = {}
    for line in DISPOSITION.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "程序":
            continue
        rows[cols[0]] = (cols[1] if len(cols) > 1 else "", cols[2] if len(cols) > 2 else "-")
    return rows


def build():
    host, bootstrap = host_binary(), bootstrap_binary()
    decisions = ledger()
    lines = [
        "# 运行时三方对照：宿主 run、自举 run、自举 run-llvm 跑同一份语料。",
        "# 归因按首条错误码（E0–E6，警告不计），不按措辞；比较的是标准输出里的程序输出。",
        "# 处置：通过 / 补齐 / 随执行线 / 保留差异；一致行必须写「通过」，分叉行不许写「通过」。",
        "# 由 tools/run-parity.py 重取，勿手改。",
        "程序\t形态\t宿主\t自举\t原生\t差异\t处置",
    ]
    started = time.monotonic()
    missing, contradicted, diverged = [], [], 0
    for name, path, shape in entries():
        legs = {
            "宿主": observe(host, "run", path),
            "自举": observe(bootstrap, "run", path),
            "原生": observe(bootstrap, "run-llvm", path),
        }
        diffs = []
        pairs = (
            ("宿主≠自举", legs["宿主"], legs["自举"]),
            ("自举≠原生", legs["自举"], legs["原生"]),
            ("宿主≠原生", legs["宿主"], legs["原生"]),
        )
        for label, one, other in pairs:
            if agree(one, other):
                continue
            # 两边都成功却仍不同：这是静默分歧，与「一侧报错」不是同一类，标出来。
            both_ok = one["state"] == "ok" and other["state"] == "ok"
            diffs.append(label + "(异文)" if both_ok else label)
        decision = decisions.get(name)
        if decision is None:
            missing.append(name)
            action = "缺处置"
        else:
            action = decision[0]
            if not diffs and action != "通过":
                contradicted.append(name)
            elif diffs and action == "通过":
                contradicted.append(name)
        if diffs:
            diverged += 1
        lines.append(
            f"{name}\t{shape}\t{cell(legs['宿主'])}\t{cell(legs['自举'])}\t{cell(legs['原生'])}\t"
            f"{','.join(diffs) if diffs else '-'}\t{action}"
        )
    OUT.mkdir(parents=True, exist_ok=True)
    TABLE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    total = time.monotonic() - started
    print(
        f"三方对照已重取：{len(lines) - 5} 个程序，{diverged} 个分叉，"
        f"三腿各跑一遍共 {total:.1f} 秒"
    )
    names = {name for name, _path, _shape in entries()}
    stale = sorted(key for key in decisions if key not in names)
    if stale:
        fail(f"处置表有陈旧行：{', '.join(stale)}；示例已删，处置行同批删")
    if missing:
        fail(f"处置表缺行：{', '.join(missing)}；表已重取，按分叉逐条登记")
    if contradicted:
        fail(f"处置与读数不符：{', '.join(contradicted)}；按读数改处置")
    if stale or missing or contradicted:
        sys.exit(2)


def check():
    """盘上自洽：不重跑，只验处置与三腿结论不矛盾、无陈旧行。"""
    if not TABLE.is_file():
        fail("缺 runtime.tsv；先跑 tools/run-parity.py")
        return False
    decisions = ledger()
    seen = set()
    problems = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "程序":
            continue
        name, action, diff = cols[0], cols[6] if len(cols) > 6 else "", cols[5]
        seen.add(name)
        if action not in ACTIONS:
            problems.append(f"{name} 处置非法：{action or '空'}")
        elif diff == "-" and action != "通过":
            problems.append(f"{name} 三腿一致，处置仍是 {action}")
        elif diff != "-" and action == "通过":
            problems.append(f"{name} 仍分叉，处置却是通过")
        if decisions.get(name, ("",))[0] != action:
            problems.append(f"{name} 处置与 runtime-disposition.tsv 不一致")
        # 两条腿都成功却给出不同正文（差异带「异文」标记）：处置说明要写明为什么。
        if "异文" in diff:
            note = decisions.get(name, ("", "-"))[1]
            if "非确定" not in note and "顺序" not in note:
                problems.append(f"{name} 两条腿都成功但输出不同，处置说明未写明缘由")
    stale = sorted(key for key in decisions if key not in seen)
    if stale:
        problems.append(f"处置表有陈旧行：{', '.join(stale)}")
    if problems:
        for one in problems:
            fail(one)
        return False
    print(f"三方对照通过：{len(seen)} 行与处置表一致")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只校盘上表，不重跑")
    args = parser.parse_args()
    if args.check:
        sys.exit(0 if check() else 2)
    build()


if __name__ == "__main__":
    main()
