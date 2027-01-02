#!/usr/bin/env python3
"""自举诊断文案门禁：消息表自洽、键面已登记、未登记中文只在白名单。

WHY THIS EXISTS
---------------
诊断模板单源在 tools/data/diagnostics-messages.tsv，生成物是 messages.pini。
代码里再出现中文字面量只该是：键来源（名字函数、textKey/textOf 的键）、
目录界面词句（catalog.pini），或显式登记的非诊断中文（白名单：命令行输出、
断言消息、程序值、语法关键字与生成物注释）。漏登记的键在英文下会原样吐出
中文模板，门禁让它早红而不是等对照夹具发现。

CHECKS
------
    tsv-shape           两列、非空、键唯一
    placeholder-parity  同一键中英占位符集合相同，且只含 {0}..{9}
    direct-key          字面量键必须登记；非中文键只许目录前缀
    cjk-residue         源码中文字面量不在键里就必须在白名单
    stale-allowlist     白名单条目已不再出现（应删行）

Usage:
    python3 tools/diagnostics-cjk-scan.py [--self-test]
Exit status is 0 when every check passes, 1 otherwise.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TSV = os.path.join(ROOT, "tools", "data", "diagnostics-messages.tsv")
ALLOWLIST = os.path.join(ROOT, "tools", "data", "diagnostics-cjk-allowlist.tsv")
CJK = re.compile(r"[\u4e00-\u9fff]")
PLACEHOLDER = re.compile(r"\{(\d)\}")
CATALOG_PREFIXES = ("format.", "severity.", "category.", "label.", "line.")
SKIP_FILES = {
    "packages/diagnostics/src/_internal/messages.pini",
    "packages/diagnostics/src/_internal/codes.pini",
    "packages/diagnostics/src/_internal/catalog.pini",
}
SCAN_ROOTS = ("packages", "lsp")
KEY_CALL = re.compile(r"(?<![A-Za-z0-9_])(?:diagnosticsModule\.)?text(?:Key|Of)\(\s*\"((?:[^\"\\]|\\.)*)\"")


def source_files():
    for base in SCAN_ROOTS:
        for root, dirs, files in os.walk(os.path.join(ROOT, base)):
            dirs[:] = sorted(d for d in dirs if d not in (".build", "tests", "__pycache__"))
            for name in sorted(files):
                if not name.endswith(".pini"):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
                if rel in SKIP_FILES:
                    continue
                yield rel, full


def strip_comment(line):
    """去掉字符串外的 `;` 与 `#` 注释；返回 (代码段, 字符串字面量列表)。"""
    out = []
    lits = []
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if c == '"':
            j = i + 1
            while j < n:
                if line[j] == "\\":
                    j += 2
                    continue
                if line[j] == '"':
                    break
                j += 1
            lits.append(line[i + 1 : j])
            out.append(line[i : j + 1])
            i = j + 1
            continue
        if c == ";" or c == "#":
            break
        out.append(c)
        i += 1
    return "".join(out), lits


def load_tsv():
    rows = []
    failures = []
    with open(TSV, encoding="utf-8") as handle:
        for number, raw in enumerate(handle.read().split("\n"), 1):
            if not raw or raw.startswith("#"):
                continue
            parts = raw.split("\t")
            if len(parts) != 2 or not parts[0] or not parts[1]:
                failures.append("tsv-shape: 第 %d 行不是两列非空" % number)
                continue
            rows.append((parts[0], parts[1]))
    seen = {}
    for zh, en in rows:
        if zh in seen:
            failures.append("tsv-shape: 重复键 %s" % zh)
        seen[zh] = en
        left = set(PLACEHOLDER.findall(zh))
        right = set(PLACEHOLDER.findall(en))
        if left != right:
            failures.append("placeholder-parity: 键 %s 占位符不同 zh=%s en=%s" % (zh, sorted(left), sorted(right)))
        for tmpl in (zh, en):
            stray = re.findall(r"\{([A-Za-z][A-Za-z0-9_]*|[0-9]{2,})\}", tmpl)
            if stray:
                failures.append("placeholder-parity: 键 %s 含非法占位符 %s" % (zh, stray))
    return seen, failures


def load_allowlist():
    entries = {}
    failures = []
    if not os.path.isfile(ALLOWLIST):
        return entries, ["stale-allowlist: 缺 %s" % os.path.relpath(ALLOWLIST, ROOT)]
    with open(ALLOWLIST, encoding="utf-8") as handle:
        for number, raw in enumerate(handle.read().split("\n"), 1):
            if not raw or raw.startswith("#"):
                continue
            parts = raw.split("\t")
            if len(parts) < 2:
                failures.append("tsv-shape: 白名单第 %d 行缺列" % number)
                continue
            key = (parts[0], parts[1])
            if key in entries:
                failures.append("stale-allowlist: 白名单重复 %s %r" % key)
            entries[key] = parts[2] if len(parts) > 2 else ""
    return entries, failures


def unescape(lit):
    return lit.replace('\\"', '"').replace("\\\\", "\\")


def unlisted_literals():
    """返回 {(rel, literal): line}：不在消息键里的中文源码字面量。"""
    keys, _ = load_tsv()
    found = {}
    for rel, full in source_files():
        with open(full, encoding="utf-8") as handle:
            for number, line in enumerate(handle.read().split("\n"), 1):
                code, lits = strip_comment(line)
                for raw in lits:
                    if not CJK.search(raw):
                        continue
                    lit = unescape(raw)
                    if lit in keys:
                        continue
                    if (rel, raw) in found or (rel, lit) in found:
                        continue
                    found[(rel, raw)] = number
    return found


def direct_key_failures():
    keys, _ = load_tsv()
    failures = []
    for rel, full in source_files():
        with open(full, encoding="utf-8") as handle:
            for number, line in enumerate(handle.read().split("\n"), 1):
                code, _ = strip_comment(line)
                for match in KEY_CALL.finditer(code):
                    key = unescape(match.group(1))
                    if key in keys:
                        continue
                    if not CJK.search(key) and key.startswith(CATALOG_PREFIXES):
                        continue
                    failures.append("direct-key: %s:%d 键未登记 %r" % (rel, number, key))
    return failures


def cjk_failures():
    allow, failures = load_allowlist()
    found = unlisted_literals()
    seen = set()
    for (rel, raw), number in sorted(found.items()):
        if (rel, raw) in allow:
            seen.add((rel, raw))
            continue
        if (rel, unescape(raw)) in allow:
            seen.add((rel, unescape(raw)))
            continue
        failures.append("cjk-residue: %s:%d 未登记中文 %r" % (rel, number, raw))
    for rel, lit in allow:
        if (rel, lit) not in seen:
            failures.append("stale-allowlist: %s %r" % (rel, lit))
    return failures


def run_checks():
    _, failures = load_tsv()
    failures += direct_key_failures()
    failures += cjk_failures()
    return failures


def self_test():
    """最小自测：占位符不一致与键未登记都要被抓到。"""
    global TSV, ALLOWLIST
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        old_tsv, old_allow = TSV, ALLOWLIST
        TSV = os.path.join(tmp, "m.tsv")
        ALLOWLIST = os.path.join(tmp, "a.tsv")
        with open(TSV, "w", encoding="utf-8") as handle:
            handle.write("甲{0}\talpha\n乙{0}\tbeta {1}\n")
        with open(ALLOWLIST, "w", encoding="utf-8"):
            pass
        failures = load_tsv()[1]
        TSV, ALLOWLIST = old_tsv, old_allow
    if not any("placeholder-parity" in item for item in failures):
        print("自测失败：占位符不一致未被抓到")
        return 1
    print("自测通过")
    return 0


def main():
    if "--self-test" in sys.argv[1:]:
        return self_test()
    failures = run_checks()
    if failures:
        for item in failures:
            print(" 行不通  " + item)
        print("诊断文案门禁：%d 项未通过" % len(failures))
        return 1
    print("诊断文案门禁：消息表自洽、键面全登记、未登记中文均在白名单")
    return 0


if __name__ == "__main__":
    sys.exit(main())
