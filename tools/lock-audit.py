#!/usr/bin/env python3
"""分锁施工的机械判据：访问器越界、取放成对、锁档对齐与台账。

表访问一律经 `tables.pini` 的访问器，故 `shared.<表>` 出现在别处即绕过唯一落点，直接报。
取放按函数体成对检查：漏放一把锁的下场是死锁而不是报错。台账只报读数，供施工前后对照。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "packages" / "backend-eval" / "src"
TABLES = "tables.pini"
INIT_FUNC = "evalSharedReset"

GROUPS = (
    ("登记", ("records", "givens", "weaks", "closures", "cells", "lazyRefs")),
    ("程序", ("program",)),
    ("句柄", ("futures", "busy")),
    ("派发", ("tasks",)),
    ("析构", ("dtors", "seqSerial")),
    ("格表", ("atomics",)),
)

KIND_OF = {
    "records": "Records",
    "givens": "Givens",
    "weaks": "Weaks",
    "closures": "Closures",
    "cells": "Cells",
    "lazyRefs": "LazyRefs",
    "futures": "Futures",
    "dtors": "Dtors",
    "atomics": "Atomics",
    "program": "Program",
    "seqSerial": "SeqSerial",
}

FIELD_GROUP = {field: group for group, fields in GROUPS for field in fields}
FIELDS = "|".join(FIELD_GROUP)
TABLE_FIELDS = "|".join(KIND_OF)

BYPASS_RE = re.compile(r"shared\.(" + TABLE_FIELDS + r")[^A-Za-z0-9_]")
CALL_RE = re.compile(
    r"\beval(Records|Givens|Weaks|Closures|Cells|LazyRefs|Futures|Dtors|Atomics"
    r"|ProgramCode|Program|SeqSerial)"
    r"(At|Set|Add|Len|Count|Ready|Take|Reset)\("
)
LOCK_RE = re.compile(r"\bevalLockGroup\(")
UNLOCK_RE = re.compile(r"\bevalUnlockGroup\(")
GLOBAL_LOCK_RE = re.compile(r"\bevalGlobal(?:Lock|Unlock)\(")
DEF_RE = re.compile(r"^([^\s#;\[\|]+)\|(?:self|own|func|test|unsafe|foreign)\b")
STAGE_RE = re.compile(r"evalLockStage\|func\(\)\s*->\s*\(I32,\):\s*return\s+(\d+)")
STAGE_NAME = {0: "整片锁", 1: "共指锁", 2: "分族锁"}
COMMENT_PREFIX = (";", "#")


def scan(path):
    """逐函数体累计取放次数，同时记访问器调用数、越界访问与整片锁调用数。"""
    pairs = []
    calls = {}
    bypass = []
    global_locked = 0
    name = None
    locked = unlocked = 0
    is_tables = path.name == TABLES
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        body = line.strip()
        if not body or body.startswith(COMMENT_PREFIX):
            continue
        if not line[:1].isspace():
            if name is not None:
                pairs.append((name, locked, unlocked))
            found = DEF_RE.match(line)
            name = found.group(1).strip() if found else None
            locked = unlocked = 0
        if not is_tables and name != INIT_FUNC and BYPASS_RE.search(line):
            bypass.append((path.relative_to(ROOT).as_posix(), lineno, body))
        for kind, op in CALL_RE.findall(line):
            key = kind + op
            calls[key] = calls.get(key, 0) + 1
        global_locked += len(GLOBAL_LOCK_RE.findall(line))
        if name is not None:
            locked += len(LOCK_RE.findall(line))
            unlocked += len(UNLOCK_RE.findall(line))
    if name is not None:
        pairs.append((name, locked, unlocked))
    return pairs, calls, bypass, global_locked


def read_stage():
    """读锁档：定义缺席答 -1，免得脚本静默按整片锁放过。"""
    path = SRC / "api" / "run.pini"
    if not path.is_file():
        return -1
    found = STAGE_RE.search(path.read_text(encoding="utf-8"))
    return int(found.group(1)) if found else -1


def main():
    files = sorted(SRC.rglob("*.pini"))
    if not files:
        print(f" 行不通  [锁审计] 未找到源文件 {SRC}", file=sys.stderr)
        return 2

    calls = {}
    broken = []
    bypass = []
    global_locked = 0
    pair_counts = [0, 0]
    for path in files:
        pairs, file_calls, file_bypass, file_global = scan(path)
        global_locked += file_global
        bypass.extend(file_bypass)
        for key, count in file_calls.items():
            calls[key] = calls.get(key, 0) + count
        for name, locked, unlocked in pairs:
            pair_counts[0] += locked
            pair_counts[1] += unlocked
            if locked != unlocked:
                broken.append((path.relative_to(ROOT).as_posix(), name, locked, unlocked))

    stage = read_stage()
    print("lock-audit 访问面台账")
    total = 0
    for group, fields in GROUPS:
        detail = []
        subtotal = 0
        for field in fields:
            kind = KIND_OF.get(field)
            if kind is None:
                continue
            count = sum(value for key, value in calls.items() if key.startswith(kind))
            if count:
                detail.append(f"{kind} {count}")
                subtotal += count
        total += subtotal
        line = " · ".join(detail) if detail else "—"
        print(f"  {group}  {subtotal:4d}  {line}")
    print(f"  访问器调用合计 {total} 次")
    print(f"锁档 {stage} {STAGE_NAME.get(stage, '未知')} · 取锁 {pair_counts[0]} 次 · 放锁 {pair_counts[1]} 次 · 整片锁取放 {global_locked} 次")

    failed = False
    if bypass:
        print(" 行不通  [锁审计] 绕过访问器直接访问表：", file=sys.stderr)
        for where, lineno, body in bypass:
            print(f"  {where}:{lineno}  {body}", file=sys.stderr)
        failed = True
    if broken:
        print(" 行不通  [锁审计] 取放不成对：", file=sys.stderr)
        for where, name, locked, unlocked in broken:
            print(f"  {where}  {name}  取 {locked} 放 {unlocked}", file=sys.stderr)
        failed = True
    if stage < 0:
        print(" 行不通  [锁审计] 读不到 evalLockStage", file=sys.stderr)
        failed = True
    if stage >= 1 and pair_counts[0] == 0:
        print(" 行不通  [锁审计] 锁档已过整片锁而组锁无调用点", file=sys.stderr)
        failed = True
    if stage == 1 and global_locked > 0:
        print(" 行不通  [锁审计] 共指锁复用整片锁，仍有整片锁取用即自死锁", file=sys.stderr)
        failed = True

    if failed:
        return 1
    print("结果：通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
