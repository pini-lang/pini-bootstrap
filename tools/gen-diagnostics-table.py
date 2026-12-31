#!/usr/bin/env python3
"""生成 diagnostics 包的诊断码表。

码表源自主机诊断资源 `Diagnostics.{en,zh}.toml`：自举编译器与宿主必须吐同一组稳定码，
码表因此不另抄一份，而是从同一份资源生成；两语言同码同字段才出表。产物是 Pini 源码，构建与运行都不读 TOML。

用法：
  python3 tools/gen-diagnostics-table.py            # 写入生成物
  python3 tools/gen-diagnostics-table.py --check    # 只校验生成物是否最新
"""

import os
import re
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pini_source import pini_string  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.environ.get("PINI_SEED_ROOT") or os.path.join(ROOT, ".seed", "pini-swift")
if not os.path.isdir(SEED):
    raise SystemExit(f" 行不通  [种子] 缺 {SEED}；先 bash tools/seed.sh")
RESOURCES = os.path.join(SEED, "Sources", "PiniSemantics", "Resources")
OUTPUT = os.path.join(
    ROOT, "packages", "diagnostics", "src", "_internal", "codes.pini")
CODE_KEY = re.compile(r"E[0-9]-[0-9]{3}")


def load_table(language):
    """读一种语言的资源表：码 → {message, suggestion}。

    只收 `E{域}-{三位}` 码段；`labels` 标签组与按码分组的载荷段（如 `E2-005_r01`）不是码。
    """
    path = os.path.join(RESOURCES, "Diagnostics.%s.toml" % language)
    with open(path, "rb") as handle:
        table = tomllib.load(handle)
    codes = {}
    for key in sorted(table):
        if not CODE_KEY.fullmatch(key):
            continue
        fields = table[key]
        message = fields.get("message", "")
        if not message:
            raise SystemExit("生成器：%s 的 %s 没有消息模板，码表不能有空消息。" % (language, key))
        codes[key] = (message, fields.get("suggestion", ""))
    if not codes:
        raise SystemExit("生成器：%s 没有解析出任何诊断码。" % path)
    return codes


def load_codes():
    """两语言码表：码集与码级字段须一致，返回 (codes, zh, en)。"""
    zh = load_table("zh")
    en = load_table("en")
    if set(zh) != set(en):
        only_zh = sorted(set(zh) - set(en))
        only_en = sorted(set(en) - set(zh))
        raise SystemExit("生成器：两语言码集不一致；仅 zh：%s；仅 en：%s" % (only_zh, only_en))
    for code in sorted(zh):
        if (len(zh[code][1]) == 0) != (len(en[code][1]) == 0):
            raise SystemExit("生成器：%s 的建议只登记了一种语言。" % code)
    return sorted(zh), zh, en


def match_block(codes, table, index):
    """生成一张按码查值的 match 块；无值项跳过，未登记落空串。"""
    lines = ["    match _code:"]
    for code in codes:
        value = table[code][index]
        if not value:
            continue
        lines.append('        case "%s":' % code)
        lines.append('            return "%s"' % pini_string(value.encode("utf-8")))
    lines.append("        case _:")
    lines.append('            return ""')
    return lines


def build(codes, zh, en):
    lines = [
        "; 本文件由 tools/gen-diagnostics-table.py 生成，勿手改。",
        "; 源自主机诊断资源的 en 与 zh 两表；只收码段，载荷段与标签组不入表。",
        "",
        "; 已登记的诊断码数量，供门禁核对表规模。",
        "diagnosticCodeCount::func() -> (I32,):",
        "    return %d" % len(codes),
        "",
        "; 码的消息模板：按语言取；未登记答空串。",
        "diagnosticMessage::func(_code: String, _language: Language,) -> (String,):",
        "    if _language == .languageZh:",
    ]
    lines += ["    " + one for one in match_block(codes, zh, 0)]
    lines += match_block(codes, en, 0)
    lines += [
        "",
        "; 码的修复建议模板：按语言取；没有建议与未登记都答空串。",
        "diagnosticSuggestion::func(_code: String, _language: Language,) -> (String,):",
        "    if _language == .languageZh:",
    ]
    lines += ["    " + one for one in match_block(codes, zh, 1)]
    lines += match_block(codes, en, 1)
    lines.append("")
    return "\n".join(lines)


def main():
    codes, zh, en = load_codes()
    text = build(codes, zh, en)
    check = "--check" in sys.argv[1:]
    if check:
        try:
            with open(OUTPUT, encoding="utf-8") as handle:
                current = handle.read()
        except FileNotFoundError:
            print("生成器：缺少生成物 %s，先不带 --check 跑一次。" % OUTPUT, file=sys.stderr)
            return 1
        if current != text:
            print("生成器：%s 与主机诊断表不一致，重新生成并提交。" % OUTPUT, file=sys.stderr)
            return 1
        print("生成器：诊断码表与主机诊断资源一致（%d 个码）。" % len(codes))
        return 0
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("生成器：写入 %s（%d 个码）。" % (OUTPUT, len(codes)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
