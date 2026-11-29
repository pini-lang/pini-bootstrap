#!/usr/bin/env python3
"""语料取样面：程序表、执行表、三方对照共用同一条枚举规则。

规则只有一份：单文件 `.pini` 算一个程序，带清单的目录算一个程序，其余（黄金输出、
说明、基线）不算。三处各写一遍时，漏改一处就会出现「一张表有这一行、另一张没有」
的假绿——覆盖门禁正是按行集相等判的。

根可以给多个：宿主仓的 examples 之外，本仓 fixtures/parity 放对照专用语料（自带 C 库
或只在某条腿上成立的那类），两者同一套规则、同一张表。名字跨根重复即配置错误。
"""

from pathlib import Path

SKIP = ("golden", "README.md", "gate-baseline.tsv")

FILE = "单文件"
PACKAGE = "目录"


def entries(*roots):
    """枚举各根下的语料：返回 (名字, 路径, 形态)，按根序与名字排序。"""
    found = []
    seen = {}
    for root in roots:
        base = Path(root)
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if path.name in SKIP:
                continue
            if path.is_file() and path.suffix == ".pini":
                name, shape = path.stem, FILE
            elif path.is_dir() and (path / "pini.toml").is_file():
                name, shape = path.name, PACKAGE
            else:
                continue
            if name in seen:
                raise SystemExit(f" 行不通  [语料面] 名字重复：{name}（{seen[name]} 与 {path}）")
            seen[name] = path
            found.append((name, path, shape))
    return found
