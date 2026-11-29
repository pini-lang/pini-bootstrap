#!/usr/bin/env python3
"""构造矩阵：规范里的可执行构造，两侧解释通道各自实现到哪一步。

WHY THIS EXISTS
---------------
解释器缺什么一直是撞出来的：先撞一个嵌套落点，再撞一个 `nil` 求值。缺口清单写在计划件里也只是
散文，下一轮改动没人拿它对账。这份矩阵把「规范要求的构造 × 两侧实现点 × 现状」做成一张表，
并由源码分派分支反查表格是否过期。

WHERE THE STATE COMES FROM
    自举：`packages/syntax/src/api/ast.pini` 的 ExprKind / StmtKind 是构造全集；
          `packages/evaluator` 里出现 `exprKindTag(.exprXxx)` / `stmtKindTag(.stmtXxx)` 即该构造有分支。
    宿主：`Sources/PiniIR/IR/IRNode.swift` 的 IRExpr / IRStmt 是构造全集；
          `IRExecutor.swift` 里出现 `case .xxx` 即该构造有分支。
    两侧都是「源码里有分支」才算实现 —— 文档、计划、注释都不作数。

WHAT IT CHECKS
    1. 矩阵的标签列并集等于两侧全集（`*Unknown` 哨兵除外），漏登记即红。
    2. 现状「实现」的标签必须在分派集里；在分派集里却记成「显式拒绝」「未登记」也算过期。
    3. 现状「显式拒绝」必须给出诊断码，否则无法与「未登记」区分。
    4. 缺口集等于 `interp-gaps.tsv` 的登记集：新增未登记即红，登记过期（已修好未删行）也红。

用法：python3 tools/interp-coverage.py [--list] [--check] [--strict]
    --list   打印两侧全集与命中情况，供填表
    --check  校矩阵与源码一致，并校缺口集与基线相等
    --strict 缺口不为零即判红（收口后启用）
"""

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST_SOURCES = Path(os.environ.get("PINI_HOST_SOURCES") or ROOT.parent / "pini-swift" / "Sources")
TABLE = ROOT / "tests" / "parity" / "interp-coverage.tsv"
GAPS = ROOT / "tests" / "parity" / "interp-gaps.tsv"

AST = ROOT / "packages" / "syntax" / "src" / "api" / "ast.pini"
EVALUATOR = ROOT / "packages" / "evaluator" / "src" / "api"
IR_NODE = HOST_SOURCES / "PiniIR" / "IR" / "IRNode.swift"
EXECUTOR = HOST_SOURCES / "PiniHost" / "Interpreter" / "IRExecutor.swift"

STATES = ("实现", "显式拒绝", "未登记")


def fail(message):
    print(f" 行不通  [构造矩阵] {message}", file=sys.stderr)


def read(path):
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8-sig")


def enum_items(text, name):
    """取 `[Name]` 段里的枚举项；注释行不算项。"""
    hit = re.search(rf"^\[{name}\]\n(.*?)(?=\n\[|\Z)", text, re.M | re.S)
    if not hit:
        return []
    return [
        line.strip()
        for line in hit.group(1).splitlines()
        if line.strip() and not line.strip().startswith(";")
    ]


def swift_cases(text, name):
    """取顶层 `enum Name` 的 case 名；同名枚举只认第一个。"""
    lines = text.splitlines()
    starts = [
        (index, match.group(1))
        for index, line in enumerate(lines)
        if (match := re.match(r"^(?:public )?(?:indirect )?enum (\w+)", line))
    ]
    for order, (index, found) in enumerate(starts):
        if found != name:
            continue
        end = starts[order + 1][0] if order + 1 < len(starts) else len(lines)
        return [
            match.group(1)
            for line in lines[index:end]
            if (match := re.match(r"^\s+case (\w+)", line))
        ]
    return []


def bootstrap_sets():
    ast = read(AST)
    bodies = ""
    for path in sorted(EVALUATOR.rglob("*.pini")):
        bodies += read(path)
    exprs = [item for item in enum_items(ast, "ExprKind") if not item.endswith("Unknown")]
    stmts = [item for item in enum_items(ast, "StmtKind") if not item.endswith("Unknown")]
    handled_expr = set(re.findall(r"exprKindTag\(\.(\w+)\)", bodies))
    handled_stmt = set(re.findall(r"stmtKindTag\(\.(\w+)\)", bodies))
    return exprs, stmts, handled_expr, handled_stmt


def host_sets():
    node = read(IR_NODE)
    executed = set(re.findall(r"case \.(\w+)", read(EXECUTOR)))
    exprs = swift_cases(node, "IRExpr")
    stmts = swift_cases(node, "IRStmt")
    return exprs, stmts, executed


def read_table():
    """矩阵行：构造、规范、自举标签、宿主标签、自举现状、宿主现状、说明。"""
    text = read(TABLE)
    if not text:
        fail(f"缺矩阵 {TABLE}；先 --list 看两侧标签再按规范归组")
        return []
    rows = []
    header = None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if header is None:
            header = cells
            continue
        if len(cells) < 7:
            fail(f"第 {number} 行只有 {len(cells)} 列，要七列")
            continue
        rows.append(
            {
                "construct": cells[0],
                "clause": cells[1],
                "bootstrap": [x for x in cells[2].split(",") if x],
                "host": [x for x in cells[3].split(",") if x],
                "bootstrapState": cells[4],
                "hostState": cells[5],
                "note": cells[6],
                "line": number,
            }
        )
    return rows


def read_gaps():
    """缺口基线：构造 → (归属, 说明)。缺表答 None，由调用方判红。"""
    if not GAPS.is_file():
        return None
    rows = {}
    for line in GAPS.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "构造":
            continue
        if len(cols) < 3:
            fail(f"缺口基线行不足三列：{line}")
            continue
        rows[cols[0]] = (cols[1], cols[2])
    return rows


def check(rows, strict):
    problems = []
    if not rows:
        return 1
    exprs, stmts, handled_expr, handled_stmt = bootstrap_sets()
    host_exprs, host_stmts, executed = host_sets()
    if not exprs:
        fail("抽不到自举枚举全集；路径或格式变了")
        return 1
    if HOST_SOURCES.is_dir() and not host_exprs:
        fail("抽不到宿主枚举全集；路径或格式变了")
        return 1
    if not HOST_SOURCES.is_dir():
        print(f"注意  宿主源码不在 {HOST_SOURCES}，本次只校自举侧")

    registered_bootstrap = {tag for row in rows for tag in row["bootstrap"]}
    registered_host = {tag for row in rows for tag in row["host"]}

    for tag in exprs + stmts:
        if tag not in registered_bootstrap:
            problems.append(f"自举标签未登记：{tag}")
    if HOST_SOURCES.is_dir():
        for tag in host_exprs + host_stmts:
            if tag not in registered_host:
                problems.append(f"宿主标签未登记：{tag}")

    for row in rows:
        for side in ("bootstrapState", "hostState"):
            if row[side] == "显式拒绝" and not re.search(r"E[0-9]-[0-9]{3}", row["note"]):
                problems.append(f"{row['construct']}：记「显式拒绝」，说明列没给诊断码")
        for tag in row["bootstrap"]:
            implemented = tag in handled_expr or tag in handled_stmt
            state = row["bootstrapState"]
            if state not in STATES:
                problems.append(f"{row['construct']}：自举现状「{state}」不在三态里")
            elif state == "实现" and not implemented:
                if "内部节点" not in row["note"] and "展开期" not in row["note"]:
                    problems.append(f"{row['construct']}：记「实现」，但求值器没有 {tag} 的分支")
            elif state != "实现" and implemented:
                if "fail-loud" not in row["note"]:
                    problems.append(f"{row['construct']}：记「{state}」，但求值器已有 {tag} 的分支")
        if not HOST_SOURCES.is_dir():
            continue
        for tag in row["host"]:
            implemented = tag in executed
            state = row["hostState"]
            if state not in STATES:
                problems.append(f"{row['construct']}：宿主现状「{state}」不在三态里")
            elif state == "实现" and not implemented:
                problems.append(f"{row['construct']}：记「实现」，但执行器没有 {tag} 的分支")
            elif state != "实现" and implemented:
                if "fail-loud" not in row["note"]:
                    problems.append(f"{row['construct']}：记「{state}」，但执行器已有 {tag} 的分支")

    gaps = [row["construct"] for row in rows if "未登记" in (row["bootstrapState"], row["hostState"])]
    baseline = read_gaps()
    if baseline is None:
        problems.append(f"缺缺口基线 {GAPS}；未登记构造要先登记归属再进矩阵")
    else:
        known = set(baseline)
        constructs = {row["construct"] for row in rows}
        for name in gaps:
            if name not in known:
                problems.append(f"新增未登记构造：{name}；修掉，或在 interp-gaps.tsv 登记归属")
        for name in sorted(known - set(gaps)):
            problems.append(f"缺口基线过期：{name} 已不再是缺口，删掉这一行")
        for name in sorted(known - constructs):
            problems.append(f"缺口基线里的构造不在矩阵：{name}；名字对不上就是登记错了")
    for problem in problems:
        fail(problem)
    if problems:
        return 1
    print(f"构造矩阵通过：{len(rows)} 行；自举 {len(exprs) + len(stmts)} 个标签、宿主 {len(host_exprs) + len(host_stmts)} 个标签全部有归属")
    if gaps:
        print(f"未登记构造 {len(gaps)} 条（基线登记 {len(baseline)} 条）：{'、'.join(gaps)}")
        if strict:
            fail("--strict 下缺口不为零")
            return 1
    return 0


def emit():
    """初稿：按标签出两列，现状按分派集填，供照着规范归组与改写构造名。"""
    exprs, stmts, handled_expr, handled_stmt = bootstrap_sets()
    host_exprs, host_stmts, executed = host_sets()
    print("自举表达式（有分支 -> 实现）")
    for tag in exprs:
        print(f"  {tag:22} {'实现' if tag in handled_expr else '未登记'}")
    print("自举语句")
    for tag in stmts:
        print(f"  {tag:22} {'实现' if tag in handled_stmt else '未登记'}")
    print("宿主表达式")
    for tag in host_exprs:
        print(f"  {tag:22} {'实现' if tag in executed else '未登记'}")
    print("宿主语句")
    for tag in host_stmts:
        print(f"  {tag:22} {'实现' if tag in executed else '未登记'}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="构造矩阵：规范构造 × 两侧实现点 × 现状")
    parser.add_argument("--list", action="store_true", help="打印两侧全集与命中情况")
    parser.add_argument("--check", action="store_true", help="校矩阵与源码一致")
    parser.add_argument("--strict", action="store_true", help="缺口不为零即判红")
    args = parser.parse_args()
    if args.list:
        return emit()
    return check(read_table(), args.strict)


if __name__ == "__main__":
    sys.exit(main())
