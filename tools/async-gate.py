#!/usr/bin/env python3
"""跨四通道异步门禁：异步语料同时跑宿主解释器、宿主 LLVM、自举 LLVM 与自举 eval。

语料两源：
  - 宿主 examples 下含 `=>` 的并发示例（三条 run 腿）
  - fixtures/async-gate 下的单文件夹具（主入口与测试函数跑同一场景，四腿比对）

每腿带 PINI_YIELD_REPORT=1 收集让出计数；比对标准输出、退出码与计数。
输出一致、退出码一致、且有报告的腿之间计数一致才算通过；某腿无报告只记降级、不降低输出判据。
自举 eval 不能直接跑单文件入口，故把夹具复制成临时包、以 test 入口调用同一场景。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = Path(os.environ.get("PINI_SEED_ROOT") or ROOT / ".seed" / "pini-swift")
FIXTURES = ROOT / "fixtures" / "async-gate"
REPORT = re.compile(r"pini-yield-report: bodies-suspended=(\d+)")
EVAL_TAIL = re.compile(r"(?m)^测试目标")
TIMEOUT = 120
# 多任务并发打印的示例：行序随调度，按行集比较；其余语料逐字节比较。
UNORDERED = {"concurrency"}


def fail(message):
    print(f" 行不通  [异步门禁] {message}", file=sys.stderr)
    return 2


def host_binary():
    path = Path(os.environ.get("PINI_HOST_BIN") or (SEED / ".build" / "release" / "pini"))
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺宿主产物 {path}；先跑 tools/seed.sh 或 swift build -c release")
        sys.exit(2)
    return path


def bootstrap_binary():
    path = Path(
        os.environ.get("PINI_BOOTSTRAP_BIN") or (ROOT / ".build" / "release" / "bin" / "pini")
    )
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺自举产物 {path}；先 bash tools/build.sh")
        sys.exit(2)
    return path


def yield_count(text):
    hit = REPORT.search(text)
    return int(hit.group(1)) if hit else None


def clean_output(text, strip_eval_tail=False):
    if strip_eval_tail:
        text = EVAL_TAIL.split(text, maxsplit=1)[0]
    lines = [line for line in text.splitlines() if not REPORT.search(line)]
    return "\n".join(lines).strip("\n")


def run_leg(command, env):
    merged = dict(os.environ)
    merged["PINI_YIELD_REPORT"] = "1"
    merged.update(env)
    try:
        done = subprocess.run(
            command, cwd=str(ROOT), env=merged, capture_output=True, text=True, timeout=TIMEOUT
        )
    except subprocess.TimeoutExpired:
        return {"rc": 124, "out": "", "yield": None, "note": "超时"}
    return {
        "rc": done.returncode,
        "out": clean_output(done.stdout),
        "yield": yield_count(done.stdout + "\n" + done.stderr),
        "note": "",
    }


def eval_leg(bootstrap, fixture):
    """把夹具包装成临时包，以测试入口调同一场景，在自举 eval 通道执行。"""
    work = Path(tempfile.mkdtemp(prefix="async-gate-"))
    try:
        pkg = work / "pkg"
        (pkg / "src").mkdir(parents=True)
        (pkg / "tests").mkdir()
        (pkg / "pini.toml").write_text(
            '[package]\nname = "gate"\n\n[lib]\nname = "gate"\nentry = "src/api.pini"\n\n'
            '[[test]]\nname = "gate-tests"\nentry = "tests"\n',
            encoding="utf-8",
        )
        text = fixture.read_text(encoding="utf-8")
        # 库只放场景与入口；夹具自带的测试函数不复制，由包内测试文件统一调用改名后的入口。
        cut = re.search(r"(?m)^\S+\|test\(\)", text)
        if cut:
            text = text[: cut.start()]
        text = text.replace("main|func() -> ():", "entry|func() -> ():")
        (pkg / "src" / "api.pini").write_text(text, encoding="utf-8")
        (pkg / "tests" / "gate_test.pini").write_text(
            "门|test() -> ():\n    entry()\n    return\n", encoding="utf-8"
        )
        merged = dict(os.environ)
        merged["PINI_YIELD_REPORT"] = "1"
        try:
            done = subprocess.run(
                [str(bootstrap), "test", str(pkg), "--backend", "eval"],
                cwd=str(ROOT),
                env=merged,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return {"rc": 124, "out": "", "yield": None, "note": "超时"}
        return {
            "rc": done.returncode,
            "out": clean_output(done.stdout, strip_eval_tail=True),
            "yield": yield_count(done.stdout + "\n" + done.stderr),
            "note": "",
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cases():
    out = []
    examples = SEED / "examples"
    if examples.is_dir():
        for path in sorted(examples.glob("concurrency*.pini")):
            text = path.read_text(encoding="utf-8")
            if "=>" in text:
                out.append(("example", path.stem, path))
    if FIXTURES.is_dir():
        for path in sorted(FIXTURES.glob("*.pini")):
            out.append(("fixture", path.stem, path))
    return out


def main():
    parser = argparse.ArgumentParser(description="跨四通道异步门禁")
    parser.add_argument("--filter", default="", help="只跑名字含该文本的语料")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    host = host_binary()
    boot = bootstrap_binary()
    rows = []
    failed = 0
    for kind, name, path in cases():
        if args.filter and args.filter not in name:
            continue
        legs = [
            ("host-run", run_leg([str(host), "run", str(path)], {})),
            ("host-llvm", run_leg([str(host), "run-llvm", str(path)], {})),
            ("boot-llvm", run_leg([str(boot), "run-llvm", str(path)], {})),
        ]
        if kind == "fixture":
            legs.append(("boot-eval", eval_leg(boot, path)))
        problems = []
        if name in UNORDERED:
            outs = {leg: "\n".join(sorted(data["out"].splitlines())) for leg, data in legs}
        else:
            outs = {leg: data["out"] for leg, data in legs}
        rcs = {leg: data["rc"] for leg, data in legs}
        if len(set(outs.values())) != 1:
            problems.append("输出不一致")
        if set(rcs.values()) != {0}:
            problems.append("退出码非零")
        # 无挂起时解释通道不注册报告钩子，不打印即零次让出。
        yields = {leg: (0 if data["yield"] is None else data["yield"]) for leg, data in legs}
        if len(set(yields.values())) != 1:
            problems.append("让出计数不一致")
        status = "ok" if not problems else "fail"
        if problems:
            failed += 1
        rows.append((status, kind, name, legs, problems))
        count_text = ",".join(f"{leg}={data['yield']}" for leg, data in legs)
        print(f"[{status}] {name} ({kind}) rc={list(rcs.values())} yields={count_text}")
        if problems or args.verbose:
            for leg, data in legs:
                preview = data["out"].replace("\n", "|")
                print(f"    {leg}: rc={data['rc']} yield={data['yield']} out=<<{preview}>>")
            if problems:
                print("    问题：" + "；".join(problems))
    if failed:
        print(f"异步门禁失败：{failed} 例不一致")
        sys.exit(1)
    print(f"异步门禁通过：{len(rows)} 例")


if __name__ == "__main__":
    main()
