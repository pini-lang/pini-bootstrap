#!/usr/bin/env python3
# tests/architecture/check-deps.py — 依赖面门禁：受限包不得直接依赖语法与语义层。
# 判据按直接依赖判，不按传递闭包；退出码 1 表示违约，读不到清单同样判违约。

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 受限包到禁止依赖：解释后端看得见 ir，看不见 AST，重建语义因此没有材料。
RULES = {
    "packages/backend-eval": ["syntax", "semantics", "module_loader"],
}


def parse_require(text: str) -> list[str]:
    """读 [require] 段的键表；段外的行不计。"""
    names: list[str] = []
    inside = False
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("["):
            inside = s == "[require]"
            continue
        if not inside or not s or s.startswith("#"):
            continue
        if "=" in s:
            names.append(s.split("=", 1)[0].strip())
    return names


def self_test() -> bool:
    """阳性对照：含禁止依赖的清单必须被认出，段外的键不得混入。"""
    sample = '[package]\nname = "x"\n\n[require]\nsemantics = "*"\nir = "*"\n\n[lib]\nsyntax = "y"\n'
    names = parse_require(sample)
    ok = "semantics" in names and "ir" in names and "syntax" not in names
    if not ok:
        print(" 行不通  [依赖面] 阳性对照失败：抽取式失灵（不等于全部合规）", file=sys.stderr)
    return ok


def main() -> int:
    if not self_test():
        return 1
    bad = 0
    for package, forbidden in sorted(RULES.items()):
        path = os.path.join(ROOT, package, "pini.toml")
        if not os.path.isfile(path):
            print(f" 行不通  [依赖面] 读不到 {package}/pini.toml")
            bad += 1
            continue
        with open(path, encoding="utf-8") as f:
            names = parse_require(f.read())
        for name in forbidden:
            if name in names:
                print(f" 行不通  [依赖面] {package} 直接依赖了 {name}")
                bad += 1
    if bad:
        return 1
    print(f"[依赖面] 通过（{len(RULES)} 个受限包；判据含阳性对照）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
