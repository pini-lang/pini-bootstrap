#!/usr/bin/env python3
"""运行时两方对照：同一份语料跑宿主 run 与自举 run-llvm，比输出与首条诊断码。

WHY THIS EXISTS
---------------
自举侧不再有解释执行的 `run`，可执行面只剩原生发射；宿主那条腿仍在场，于是「两套实现
给不同答案」这种最该先发现的事，不必等人手跑才知道。

语料面 = 宿主仓 `examples` 加本仓 `fixtures/parity`：同一套枚举规则，后者的判据不随种子升版漂移。

WHAT IT COMPARES
    成功：两腿标准输出逐字节相同
    失败：首条错误码相同，且标准输出里的程序输出相同（措辞不参与比较，两侧文案各写各的）

归因只认错误域 E0–E6：E7 是警告，语义提醒先于运行结果出现，拿它当归因会把整行记到别处去。

WHAT IT WRITES
    tests/parity/runtime.tsv               每个示例两腿结论与差异归因
人工来源（不生成，只读）：
    tests/parity/runtime-disposition.tsv   每个示例的去向；一致写「通过」，分叉写去向与理由
    tests/parity/runtime-smoke.tsv         子集的选行与覆盖意图；读数以 runtime.tsv 为准

用法：python3 tools/run-parity.py [--check | --smoke]
    --check  只校盘上表与处置表自洽、行集覆盖当前示例，不重跑
    --smoke  只跑子集的选行，读数逐列对 runtime.tsv（每次提交跑这个）
"""

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import example_set  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = Path(os.environ.get("PINI_SEED_ROOT") or ROOT / ".seed" / "pini-swift")
OUT = ROOT / "tests" / "parity"
EXAMPLES = SEED / "examples"
# 对照专用语料：自带 C 库或只在某条腿上成立的那类不进宿主仓示例，放本仓随仓走。
PARITY_FIXTURES = ROOT / "fixtures" / "parity"
DISPOSITION = OUT / "runtime-disposition.tsv"
TABLE = OUT / "runtime.tsv"
SMOKE = OUT / "runtime-smoke.tsv"
TIMEOUT = 120

DIAG = re.compile(r"\[(E[0-6]-[0-9]{3})\]")
ACTIONS = ("通过", "补齐", "随执行线", "保留差异")


def fail(message):
    print(f" 行不通  [两方对照] {message}", file=sys.stderr)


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
    """取样面：与程序表、执行表同一条规则，规则本身在 example_set。"""
    return example_set.entries(EXAMPLES, PARITY_FIXTURES)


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


def measure(path, host, bootstrap):
    """两腿各跑一遍，返回读数与差异。

    差异标记只在这里定义：出表、子集比对、静默分歧的 `(异文)` 都由它判，
    两处各写一遍就会出现「表里记分叉、门禁算一致」的假绿。
    """
    legs = {
        "宿主": observe(host, "run", path),
        "原生": observe(bootstrap, "run-llvm", path),
    }
    diffs = []
    one, other = legs["宿主"], legs["原生"]
    if not agree(one, other):
        # 两边都成功却仍不同：这是静默分歧，与「一侧报错」不是同一类，标出来。
        both_ok = one["state"] == "ok" and other["state"] == "ok"
        diffs.append("宿主≠原生(异文)" if both_ok else "宿主≠原生")
    return legs, diffs


def diff_matches(want, got):
    """差异列：标了「异文」的条目可缺，其余须一致；多出或确定项变化算变。"""
    def classify(text):
        firm, loose = set(), set()
        for one in text.split(","):
            if one and one != "-":
                if one.endswith("(异文)"):
                    loose.add(one[: -len("(异文)")])
                else:
                    firm.add(one)
        return firm, loose

    want_firm, want_loose = classify(want)
    got_firm, got_loose = classify(got)
    return got_firm == want_firm and got_loose <= want_loose


def example_names():
    """当前示例集；种子缺失时答 None，调用方跳过行集校验而不是误报整表陈旧。"""
    if not EXAMPLES.is_dir():
        return None
    return {name for name, _path, _shape in entries()}


def measure_held(path, host, bootstrap, action, tries=3):
    """处置写「保留差异」的行按多次取样判。

    WHY：调度次序一类的分叉不是每次都能复现，一次读数恰好相同就写「通过」，
    等于声称确定；之后每次子集门禁都可能翻红。只在处置已写保留差异时才重采 ——
    其余行一次就够，多跑只是白花时间。
    """
    legs, diffs = measure(path, host, bootstrap)
    if action != "保留差异" or diffs:
        return legs, diffs
    for _ in range(tries - 1):
        again, again_diffs = measure(path, host, bootstrap)
        if again_diffs:
            return again, again_diffs
    return legs, diffs


def build():
    host, bootstrap = host_binary(), bootstrap_binary()
    decisions = ledger()
    lines = [
        "# 运行时两方对照：宿主 run 与自举 run-llvm 跑同一份语料。",
        "# 归因按首条错误码（E0–E6，警告不计），不按措辞；比较的是标准输出里的程序输出。",
        "# 处置：通过 / 补齐 / 随执行线 / 保留差异；一致行必须写「通过」，分叉行不许写「通过」。",
        "# 由 tools/run-parity.py 重取，勿手改。",
        "程序\t形态\t宿主\t原生\t差异\t处置",
    ]
    started = time.monotonic()
    missing, contradicted, diverged = [], [], 0
    for name, path, shape in entries():
        decision = decisions.get(name)
        action = "缺处置" if decision is None else decision[0]
        legs, diffs = measure_held(path, host, bootstrap, action)
        if decision is None:
            missing.append(name)
        else:
            if not diffs and action != "通过":
                contradicted.append(name)
            elif diffs and action == "通过":
                contradicted.append(name)
        if diffs:
            diverged += 1
        lines.append(
            f"{name}\t{shape}\t{cell(legs['宿主'])}\t{cell(legs['原生'])}\t"
            f"{','.join(diffs) if diffs else '-'}\t{action}"
        )
    OUT.mkdir(parents=True, exist_ok=True)
    TABLE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    total = time.monotonic() - started
    print(
        f"两方对照已重取：{len(lines) - 5} 个程序，{diverged} 个分叉，"
        f"两腿各跑一遍共 {total:.1f} 秒"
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
    """盘上自洽：不重跑，只验处置与两腿结论不矛盾、无陈旧行。"""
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
        name, action, diff = cols[0], cols[5] if len(cols) > 5 else "", cols[4]
        seen.add(name)
        if action not in ACTIONS:
            problems.append(f"{name} 处置非法：{action or '空'}")
        elif diff == "-" and action != "通过":
            problems.append(f"{name} 两腿一致，处置仍是 {action}")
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
    expected = example_names()
    if expected is None:
        print(f"注意  示例目录不在 {EXAMPLES}，本次跳过行集校验")
    else:
        missing = sorted(expected - seen)
        if missing:
            problems.append(f"runtime.tsv 缺行：{', '.join(missing)}；示例已加，表未重取")
        gone = sorted(seen - expected)
        if gone:
            problems.append(f"runtime.tsv 陈旧行：{', '.join(gone)}；示例已删，表未重取")
    if problems:
        for one in problems:
            fail(one)
        return False
    print(f"两方对照通过：{len(seen)} 行与处置表一致")
    return True


def host_platform():
    """平台标签：语料自带的 .dylib 只有 macOS 能载，Linux 上这几条读不通。"""
    return "macos" if sys.platform == "darwin" else "linux"


def load_smoke():
    """子集清单：程序 → (覆盖意图, 平台)。缺表或空表都算红——没有子集时这道门禁等于没接。"""
    if not SMOKE.is_file():
        fail(f"缺子集清单 {SMOKE}；按覆盖意图挑行，不照抄全表")
        return None
    rows = []
    for number, line in enumerate(SMOKE.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "程序":
            continue
        rows.append(
            (
                cols[0],
                cols[1] if len(cols) > 1 else "-",
                cols[2] if len(cols) > 2 else "任意",
                number,
            )
        )
    if not rows:
        fail(f"{SMOKE} 只有表头，没有子集")
        return None
    return rows


def expected_cells():
    """盘上读数：程序 → (宿主, 原生, 差异)，列序与 runtime.tsv 一致。"""
    cells = {}
    if not TABLE.is_file():
        return cells
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "程序" or len(cols) < 5:
            continue
        cells[cols[0]] = tuple(cols[2:5])
    return cells


def smoke():
    """子集实跑：两腿结论必须与盘上 runtime.tsv 一致；标了异文的差异可缺。

    全量要几分钟，进不了每次提交；这里挑一批覆盖各类分叉的行，把「表被改坏」
    与「某条腿悄悄变了」都拦在提交前。读数与表不符时先重取再复核处置，不就地改期望。
    清单标了平台的按平台跳过：带 vendored `.dylib` 的语料在 Linux 上读不通，不构成回归。
    """
    rows = load_smoke()
    if rows is None:
        return False
    expected = expected_cells()
    if not expected:
        fail("缺 runtime.tsv；先跑 tools/run-parity.py")
        return False
    host, bootstrap = host_binary(), bootstrap_binary()
    known = {name: path for name, path, _shape in entries()}
    here = host_platform()
    skipped = []
    problems = []
    started = time.monotonic()
    for name, intent, platform, number in rows:
        if platform != "任意" and platform != here:
            skipped.append(name)
            continue
        path = known.get(name)
        if path is None:
            problems.append(f"第 {number} 行：示例里没有 {name}")
            continue
        if name not in expected:
            problems.append(f"第 {number} 行：{name} 不在 runtime.tsv；先重取全量")
            continue
        legs, diffs = measure(path, host, bootstrap)
        got = (
            cell(legs["宿主"]),
            cell(legs["原生"]),
            ",".join(diffs) if diffs else "-",
        )
        want = expected[name]
        if got[:2] != want[:2] or not diff_matches(want[2], got[2]):
            problems.append(
                f"{name}（{intent}）读数已变：表记 {'/'.join(want)}，实得 {'/'.join(got)}；"
                "确属预期就重取 tools/run-parity.py 并复核处置"
            )
    total = time.monotonic() - started
    ran = len(rows) - len(skipped)
    if ran == 0:
        problems.append("子集全部被平台过滤，这道门禁等于没接")
    if problems:
        for one in problems:
            fail(one)
        return False
    note = f"，跳过 {len(skipped)} 条（平台相关：{'、'.join(skipped)}）" if skipped else ""
    print(f"两方对照子集通过：{ran} 条，{total:.1f} 秒{note}")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只校盘上表，不重跑")
    parser.add_argument("--smoke", action="store_true", help="只跑子集，读数对 runtime.tsv")
    args = parser.parse_args()
    if args.check and args.smoke:
        parser.error("--check 与 --smoke 分开跑：前者校表，后者实跑")
    if args.check:
        sys.exit(0 if check() else 2)
    if args.smoke:
        sys.exit(0 if smoke() else 2)
    build()


if __name__ == "__main__":
    main()
