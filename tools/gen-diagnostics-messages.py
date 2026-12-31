#!/usr/bin/env python3
"""按双语消息表生成自举诊断消息目录。

消息键取中文源模板（gettext 式 msgid）：模板里的 `{0}` 到 `{9}` 是位置参数。
表在 tools/data/diagnostics-messages.tsv，一行一条 `中文<TAB>English`；生成物是
Pini 源码，构建与运行都不读 TSV。

用法：
  python3 tools/gen-diagnostics-messages.py           写入生成物
  python3 tools/gen-diagnostics-messages.py --check   只校验生成物是否最新
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "tools", "data", "diagnostics-messages.tsv")
OUTPUT = os.path.join(ROOT, "packages", "diagnostics", "src", "_internal", "messages.pini")


def pini_string(text):
    """把文本转成 Pini 字符串字面量内容：转义反斜杠、双引号与控制字符。"""
    out = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    return "".join(out)


def load_entries():
    """读双语消息表：返回 [(中文模板, 英文模板)]，重复键或空侧即报错。"""
    entries = []
    seen = set()
    with open(SOURCE, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 2:
                raise SystemExit("消息表第 %d 行不是两列：%s" % (number, line))
            zh, en = parts
            if not zh or not en:
                raise SystemExit("消息表第 %d 行有空列。" % number)
            if zh in seen:
                raise SystemExit("消息表第 %d 行键重复：%s" % (number, zh))
            seen.add(zh)
            entries.append((zh, en))
    if not entries:
        raise SystemExit("消息表为空。")
    return entries


def match_block(entries, index):
    """生成一张按中文源模板查译文的 match 块；缺条目落空串。"""
    lines = ["    match key:"]
    for zh, en in entries:
        value = zh if index == 0 else en
        lines.append('        case "%s":' % pini_string(zh))
        lines.append('            return "%s"' % pini_string(value))
    lines.append("        case _:")
    lines.append('            return ""')
    return lines


def build(entries):
    lines = [
        "; 本文件由 tools/gen-diagnostics-messages.py 生成，勿手改。",
        "; 源表：tools/data/diagnostics-messages.tsv；键是中文源模板，值是两种语言的成品模板。",
        "; 只收消息模板；严重度、类别名等界面词句仍在 catalog.pini。",
        "",
        "; 已登记的消息模板条数。",
        "diagnosticMessageTemplateCount::func() -> (I32,):",
        "    return %d" % len(entries),
        "",
        "; 中文消息模板：键即模板本身，原样返回；未登记答空串。",
        "messageZh::func(key: String,) -> (String,):",
    ]
    lines += match_block(entries, 0)
    lines += ["", "; 英语消息模板：按中文源模板查英文；未登记答空串，由渲染层退回键本身。",
              "messageEn::func(key: String,) -> (String,):"]
    lines += match_block(entries, 1)
    lines.append("")
    return "\n".join(lines)


def main():
    entries = load_entries()
    text = build(entries)
    check = "--check" in sys.argv[1:]
    if check:
        try:
            with open(OUTPUT, encoding="utf-8") as handle:
                current = handle.read()
        except FileNotFoundError:
            print("生成器：缺少生成物 %s，先不带 --check 跑一次。" % OUTPUT, file=sys.stderr)
            return 1
        if current != text:
            print("生成器：%s 与消息表不一致，重新生成并提交。" % OUTPUT, file=sys.stderr)
            return 1
        print("生成器：诊断消息目录与消息表一致（%d 条）。" % len(entries))
        return 0
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("生成器：写入 %s（%d 条）。" % (OUTPUT, len(entries)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
