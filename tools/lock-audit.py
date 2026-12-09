#!/usr/bin/env python3
"""分锁施工的机械判据：取放成对、档位一致与共享面访问台账。

取放按函数体成对检查：同一函数里取锁与放锁次数须相等。漏放一把的下场是死锁，
不是报错，所以这一条必须机械查。台账只报读数，供施工前后对照。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "packages" / "backend-eval" / "src"

GROUPS = (
    ("登记", ("records", "givens", "weaks", "closures", "cells", "lazyRefs")),
    ("程序", ("program",)),
    ("句柄", ("futures", "busy")),
    ("派发", ("tasks",)),
    ("析构", ("dtors", "seqSerial")),
    ("格表", ("atomics",)),
)

FIELD_GROUP = {field: group for group, fields in GROUPS for field in fields}
FIELDS = "|".join(FIELD_GROUP)

ACCESS_RE = re.compile(r"shared\.(" + FIELDS + r")[^A-Za-z0-9_]")
LOCK_RE = re.compile(r"\bevalLockGroup\(")
UNLOCK_RE = re.compile(r"\bevalUnlockGroup\(")
GLOBAL_LOCK_RE = re.compile(r"\bevalGlobal(?:Lock|Unlock)\(")
DEF_RE = re.compile(r"^([^\s#;\[\|]+)\|(?:self|own|func|test|unsafe|foreign)\b")
STAGE_RE = re.compile(r"evalLockStage\|func\(\)\s*->\s*\(I32,\):\s*return\s+(\d+)")
COMMENT_PREFIX = (";", "#")


def scan(path):
    """逐函数体累计取放次数，同时记字段访问行数与整片锁调用数。"""
    pairs = []
    hits = {}
    global_locked = 0
    name = None
    locked = unlocked = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        body = line.strip()
        if not body or body.startswith(COMMENT_PREFIX):
            continue
        if not line[:1].isspace():
            if name is not None:
                pairs.append((name, locked, unlocked))
            found = DEF_RE.match(line)
            name = found.group(1).strip() if found else None
            locked = unlocked = 0
        for field in ACCESS_RE.findall(line):
            hits[field] = hits.get(field, 0) + 1
        global_locked += len(GLOBAL_LOCK_RE.findall(line))
        if name is not None:
            locked += len(LOCK_RE.findall(line))
            unlocked += len(UNLOCK_RE.findall(line))
    if name is not None:
        pairs.append((name, locked, unlocked))
    return pairs, hits, global_locked


def read_stage():
    """读档位：定义缺席答 -1，免得脚本静默按档零放过。"""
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

    hits = {}
    broken = []
    global_locked = 0
    calls = [0, 0]
    for path in files:
        pairs, file_hits, file_global = scan(path)
        global_locked += file_global
        for field, count in file_hits.items():
            hits[field] = hits.get(field, 0) + count
        for name, locked, unlocked in pairs:
            calls[0] += locked
            calls[1] += unlocked
            if locked != unlocked:
                broken.append((path.relative_to(ROOT).as_posix(), name, locked, unlocked))

    stage = read_stage()
    print("lock-audit 共享面台账")
    total = 0
    for group, fields in GROUPS:
        parts = [f"{field} {hits.get(field, 0)}" for field in fields]
        subtotal = sum(hits.get(field, 0) for field in fields)
        total += subtotal
        print(f"  {group}  {subtotal:4d}  " + " · ".join(parts))
    print(f"  合计  {total:4d}")
    print(f"档位 {stage} · 取锁 {calls[0]} 次 · 放锁 {calls[1]} 次 · 整片锁取放 {global_locked} 次")

    failed = False
    if broken:
        print(" 行不通  [锁审计] 取放不成对：", file=sys.stderr)
        for where, name, locked, unlocked in broken:
            print(f"  {where}  {name}  取 {locked} 放 {unlocked}", file=sys.stderr)
        failed = True
    if stage < 0:
        print(" 行不通  [锁审计] 读不到 evalLockStage", file=sys.stderr)
        failed = True
    if stage >= 1 and calls[0] == 0:
        print(" 行不通  [锁审计] 档位已升而组锁无调用点；先接管调用点再升档", file=sys.stderr)
        failed = True
    if stage == 1 and global_locked > 0:
        print(" 行不通  [锁审计] 档一复用整片锁，仍有整片锁取用即自死锁", file=sys.stderr)
        failed = True

    if failed:
        return 1
    print("结果：通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
