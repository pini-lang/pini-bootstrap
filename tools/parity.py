#!/usr/bin/env python3
"""差异普查：宿主与自举在命令、通道、诊断、程序四个面上的差集。

WHY THIS EXISTS
---------------
「对齐宿主完整功能」的起点是一张差集表，不是印象。本脚本把四张表固定成可重生成的产物，
每张表的取值都来自一次真实读取或一次真实运行：命令表读两侧分派代码，通道表读宿主能力矩阵
与自举节点普查，诊断表读权威 TOML 与自举源码里的发码点，程序表把示例路径直接交给编译器
跑三条腿。表里出现「无」「异」即待办，不会被静默忽略。

WHAT IT WRITES
    tests/parity/commands.tsv     宿主每条命令的开关对自举同名项
    tests/parity/channels.tsv     通道 × 族，自举另记接通节点数与处置
    tests/parity/diagnostics.tsv  宿主码全集对自举已发码，附缺码依据
    tests/parity/programs.tsv     examples 逐个过 check / lower / emit
    tests/parity/execution.tsv    examples 逐个过 run，附首条运行期诊断与处置

人工来源（不生成，只读）：
    tests/parity/command-disposition.tsv  每个非「有」命令的去向
    tests/parity/diagnostic-basis.tsv     每条缺码的依据
    tests/parity/execution-disposition.tsv 每个示例的执行面去向
    tests/parity/channel-disposition.tsv   每个非「有」格的去向

用法：
  python3 tools/parity.py                 # 重取五张表
  python3 tools/parity.py --check         # 验三张静态表，并校两张运行表的行集与处置
  python3 tools/parity.py --check --full  # 连程序表与执行表一起重取再验（交付前跑）
"""

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import example_set  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = Path(os.environ.get("PINI_SEED_ROOT") or ROOT / ".seed" / "pini-swift")
OUT = ROOT / "tests" / "parity"
HOST_MAIN = SEED / "Sources" / "PiniCLI" / "main.swift"
SELF_MAIN = ROOT / "packages" / "driver" / "src" / "api" / "main.pini"
DIAG_TOML = SEED / "Sources" / "PiniSemantics" / "Resources" / "Diagnostics.zh.toml"
CODES_PINI = ROOT / "packages" / "diagnostics" / "src" / "_internal" / "codes.pini"
EXAMPLES = SEED / "examples"
# 对照专用语料：自带 C 库或只在某条腿上成立的那类不进宿主仓示例，放本仓随仓走。
PARITY_FIXTURES = ROOT / "fixtures" / "parity"
if not SEED.is_dir():
    raise SystemExit(f" 行不通  [种子] 缺 {SEED}；先 bash tools/seed.sh")
TIMEOUT = 120
COMMAND_DISPOSITIONS = OUT / "command-disposition.tsv"
DIAGNOSTIC_BASIS = OUT / "diagnostic-basis.tsv"
DIAGNOSTIC_DISPOSITION = OUT / "diagnostic-disposition.tsv"
EXECUTION_DISPOSITION = OUT / "execution-disposition.tsv"
CHANNEL_DISPOSITION = OUT / "channel-disposition.tsv"
CHANNEL_ACTIONS = ("补齐", "自举内部通道", "随执行线", "保留差异")


def fail(message):
    print(f" 行不通  [普查] {message}", file=sys.stderr)


def ledger(path):
    """读人工来源表：首列作键，返回第二三列。首个非注释行是表头，跳过。

    缺表返回空表，由调用方按「缺行」报出，不静默取默认值。
    """
    table = {}
    if not path.is_file():
        return table
    header = True
    for line in path.read_text(encoding="utf-8").splitlines():
        # 首行的 BOM 会让注释判定失效，整行被当表头，表头再被当数据行。
        line = line.lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if header:
            header = False
            continue
        if len(cols) >= 2:
            table[cols[0]] = (cols[1], cols[2] if len(cols) > 2 else "")
    return table


def bootstrap_binary():
    path = Path(
        os.environ.get("PINI_BOOTSTRAP_BIN")
        or (ROOT / ".build" / "release" / "bin" / "pini")
    )
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺自举产物 {path}；先 bash tools/build.sh")
        sys.exit(2)
    return path


def host_binary():
    """宿主产物：种子二进制；显式变量优先，缺了指向取种脚本。"""
    path = Path(os.environ.get("PINI_HOST_BIN") or (SEED / ".build" / "release" / "pini"))
    if not path.is_file() or not os.access(path, os.X_OK):
        fail(f"缺宿主产物 {path}；先 bash tools/seed.sh")
        sys.exit(2)
    return path


def run(command, cwd=None):
    merged = dict(os.environ)
    try:
        done = subprocess.run(
            [str(one) for one in command],
            cwd=str(cwd or ROOT),
            env=merged,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"超过 {TIMEOUT} 秒"
    return done.returncode, done.stdout, done.stderr


# ---------------------------------------------------------------- 命令表

def host_commands():
    """宿主命令 → (别名, 该 case 的正文)。正文用于取开关。"""
    text = HOST_MAIN.read_text(encoding="utf-8")
    body = text[text.index("switch command {"):]
    # 顶层 case 顶格书写，嵌套 switch 有缩进，故 ^case 只命中命令分派。
    marks = list(re.finditer(r'^case ((?:"[^"]+"(?:,\s*)?)+):', body, re.M))
    table = {}
    for index, mark in enumerate(marks):
        labels = re.findall(r'"([^"]+)"', mark.group(1))
        end = marks[index + 1].start() if index + 1 < len(marks) else len(body)
        table[labels[0]] = (labels, body[mark.end():end])
    return table


def switches_in(text):
    found = set()
    for raw in re.findall(r'"(?<!\-)(--?[A-Za-z][A-Za-z0-9=-]*)"', text):
        found.add(raw.split("=", 1)[0])
    return found


def self_commands():
    """自举子命令 → 该子命令后面的参数解析正文。

    命令名允许连字符（`run-llvm` / `test-llvm`）；全局选项（`--no-stdlib` / `--stdlib`）在
    分派之前统一摘除，对每个子命令都成立，故一并算进每条正文。
    """
    text = SELF_MAIN.read_text(encoding="utf-8")
    marks = list(re.finditer(r'args\[0\] == "([A-Za-z][A-Za-z0-9-]*)"', text))
    preamble = text[: marks[0].start()] if marks else ""
    table = {}
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        table[mark.group(1)] = preamble + text[mark.end():end]
    return table


def commands_table():
    """两个方向都交代：宿主有而自举无记「无」，自举有而宿主无记「自举独有」。

    每条非「有」的行都要有一行处置；缺行即拒生成，避免差项悬空。
    """
    host = host_commands()
    mine = self_commands()
    disposition = ledger(COMMAND_DISPOSITIONS)
    lines = ["# 命令表：宿主每条命令的开关对自举同名项，另收自举独有命令。",
             "# 状态：有 = 同名同开关；部分 = 有但缺开关；无 = 自举没有；自举独有 = 宿主没有。",
             "# 处置：自举内部通道 / 待补齐 / 保留差异 / 待核；已收口记 -。",
             "# 由 tools/parity.py 生成，勿手改；只许缩小，某行转「有」时门禁会红。",
             "命令\t宿主开关\t自举\t自举缺开关\t状态\t处置"]
    missing = []
    for name in sorted(set(host) | set(mine)):
        if name not in mine:
            wanted = ",".join(sorted(switches_in(host[name][1]))) or "-"
            cells = (name, wanted, "无", wanted, "无")
        elif name not in host:
            cells = (name, "-", "有", "-", "自举独有")
        else:
            wanted = switches_in(host[name][1])
            have = switches_in(mine[name])
            short = sorted(wanted - have)
            cells = (name, ",".join(sorted(wanted)) or "-", "有",
                     ",".join(short) or "-", "部分" if short else "有")
        entry = disposition.get(name)
        if cells[4] != "有" and entry is None:
            missing.append(name)
        lines.append("\t".join(cells) + "\t" + (entry[0] if entry else "-"))
    if missing:
        fail(f"命令处置表缺行：{', '.join(missing)}")
        sys.exit(2)
    return "\n".join(lines) + "\n", host, mine


# ---------------------------------------------------------------- 通道表

def load_capability_reach():
    path = ROOT / "tools" / "capability-reach.py"
    spec = importlib.util.spec_from_file_location("capability_reach", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def host_matrix():
    """宿主 backends --tsv：族 → 通道 → yes/no，另带 output 行。"""
    code, out, err = run([host_binary(), "backends", "--tsv"])
    if code != 0:
        fail(f"宿主 backends --tsv 失败：{err.strip()}")
        sys.exit(2)
    rows = [line.split("\t") for line in out.splitlines() if line.strip()]
    header, outputs = rows[0], rows[1]
    channels = header[1:]
    table = {}
    for row in rows[2:]:
        table[row[0]] = dict(zip(channels, row[1:]))
    return channels, table, dict(zip(channels, outputs[1:]))


def self_family_counts():
    """族 → (已声明, 已接通节点数)，取自能力普查同一套读法。"""
    reach = load_capability_reach()
    entries = reach.contract_entries()
    families = reach.family_names()
    emitted = reach.emitted_tags()
    declared = reach.declared_families()
    counts = {}
    for code, name in enumerate(families):
        mine = [tag for tag, _node, family in entries if family == code]
        counts[name] = (code in declared, sum(1 for tag in mine if tag in emitted))
    return counts


def self_structural_families(relative: str, marker: str):
    """结构转储类后端：在册即声明全族；它们不按节点分派，故每族按契约节点数记接通。

    与 llvm 列的读数口径不同：那条数的是源码里逐节点接通的类别码，这条数的是该族节点总数 ——
    统一按通用字段印，没有会漏的分支。在册判据取入口函数，缺它按未接线处理。
    """
    path = ROOT / "packages" / relative
    if not path.is_file():
        return None
    if marker not in path.read_text(encoding="utf-8"):
        return None
    reach = load_capability_reach()
    entries = reach.contract_entries()
    families = reach.family_names()
    counts = {}
    for code, name in enumerate(families):
        counts[name] = sum(1 for _tag, _node, family in entries if family == code)
    return counts


def self_json_families():
    """自举 json 后端：入口函数 jsonModule，源文件 json.pini。"""
    return self_structural_families("backend-json/src/api/json.pini", "jsonModule|func")


def self_c_families():
    """自举 C 头后端：入口函数 cHeaderModule，源文件 c_header.pini。"""
    return self_structural_families("backend-c/src/api/c_header.pini", "cHeaderModule|func")


def channels_table():
    channels, matrix, outputs = host_matrix()
    counts = self_family_counts()
    json_counts = self_json_families()
    c_counts = self_c_families()
    decisions = ledger(CHANNEL_DISPOSITION)
    lines = ["# 通道表：通道 × 族。宿主列取 backends --tsv，自举列取能力普查；「接通」是已发射的节点数。",
             "# 自举没有的通道整列为「无」，去向由 channel-disposition.tsv 给出；缺行即拒生成。",
             "# json 与 c 行的接通列记该族契约节点数：两条后端按通用字段印，不按节点分派，没有会漏的分支。",
             "# 处置：补齐 / 自举内部通道 / 随执行线 / 保留差异；两侧都没有的格与已收口格记 -。",
             "# 由 tools/parity.py 生成，勿手改；只许缩小，某格转「有」时门禁会红。",
             "通道\t产出\t族\t宿主\t自举声明\t自举接通\t状态\t处置"]
    missing = []
    used = set()
    for channel in channels:
        for family, cells in matrix.items():
            host_side = cells.get(channel, "no")
            if channel == "llvm":
                declared, reach = counts.get(family, (False, 0))
                self_decl, self_reach = ("1" if declared else "0"), str(reach)
                if not declared:
                    state = "缺" if host_side == "yes" else "异"
                elif host_side == "no":
                    state = "异"
                else:
                    state = "有" if reach > 0 else "部分"
            elif channel == "json" and json_counts is not None:
                self_decl, self_reach = "1", str(json_counts.get(family, 0))
                state = "有" if host_side == "yes" else "异"
            elif channel == "c" and c_counts is not None:
                self_decl, self_reach = "1", str(c_counts.get(family, 0))
                state = "有" if host_side == "yes" else "异"
            else:
                self_decl, self_reach = "-", "-"
                state = "无" if host_side == "yes" else "-"
            if state in ("有", "-"):
                action = "-"
            else:
                # 整列默认写通道名，单格例外写 通道/族；两级都查过才判缺行。
                cell_key = f"{channel}/{family}"
                if cell_key in decisions:
                    action, hit = decisions[cell_key][0], cell_key
                elif channel in decisions:
                    action, hit = decisions[channel][0], channel
                else:
                    missing.append(cell_key)
                    action, hit = "-", ""
                if hit:
                    used.add(hit)
                    if action not in CHANNEL_ACTIONS:
                        fail(f"通道处置非法：{hit} 取 {action or '空'}")
                        sys.exit(2)
            lines.append(
                f"{channel}\t{outputs.get(channel, '-')}\t{family}\t{host_side}\t{self_decl}\t{self_reach}\t{state}\t{action}"
            )
    if missing:
        fail(f"通道处置表缺行：{', '.join(missing)}")
        sys.exit(2)
    stale = sorted(key for key in decisions if key not in used)
    if stale:
        fail(f"通道处置表有陈旧行：{', '.join(stale)}；该格已无差异，删掉对应行")
        sys.exit(2)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 诊断表

def diagnostic_sets():
    with DIAG_TOML.open("rb") as handle:
        document = tomllib.load(handle)
    host_codes = {key for key in document if key != "labels"}
    registered = set(re.findall(r'"(E[0-9]-[0-9]{3})"', CODES_PINI.read_text(encoding="utf-8")))
    emitted = set()
    for path in sorted((ROOT / "packages").rglob("*.pini")):
        if path.name == "codes.pini" or "tests" in path.parts:
            continue
        emitted.update(re.findall(r'"(E[0-9]-[0-9]{3})"', path.read_text(encoding="utf-8")))
    return host_codes, registered, emitted


def diagnostics_table():
    """缺码必须带依据与处置：依据说该不该补，处置说谁来做、什么时候做。

    两张来源表各缺一行即拒生成，让每一条缺码都能回答「该不该补、由哪条线补」。
    """
    host_codes, registered, emitted = diagnostic_sets()
    basis = ledger(DIAGNOSTIC_BASIS)
    disposition = ledger(DIAGNOSTIC_DISPOSITION)
    lines = ["# 诊断表：宿主码全集（权威 TOML）对自举已发码。「缺」= 自举永不产出该码。",
             "# 登记列与宿主全集应当相等，不等说明码表生成物落后；已发列只数源码里的发码点。",
             "# 依据：参考件 §节号 / 仅宿主实现 / 待核（说明列写明缺哪一条款）；非缺项记 -。",
             "# 处置：补齐 / 随执行线 / 保留差异 / 仅宿主实现 / 设计预留；非缺项记 -。",
             "# 由 tools/parity.py 生成，勿手改；只许缩小。",
             "码\t宿主\t自举登记\t自举已发\t状态\t依据\t处置"]
    missing = []
    undisposed = []
    for code in sorted(host_codes | emitted):
        host_side = "1" if code in host_codes else "0"
        reg = "1" if code in registered else "0"
        sent = "1" if code in emitted else "0"
        if code not in host_codes:
            state = "自举多出"
        else:
            state = "一致" if sent == "1" else "缺"
        cell = "-"
        action = "-"
        if state == "缺":
            entry = basis.get(code)
            if entry is None:
                missing.append(code)
            else:
                cell = entry[0]
            decision = disposition.get(code)
            if decision is None:
                undisposed.append(code)
            else:
                action = decision[0]
        lines.append(f"{code}\t{host_side}\t{reg}\t{sent}\t{state}\t{cell}\t{action}")
    if missing:
        fail(f"诊断依据表缺行：{', '.join(missing)}")
        sys.exit(2)
    if undisposed:
        fail(f"诊断处置表缺行：{', '.join(undisposed)}")
        sys.exit(2)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 程序表

DIAG_LOCATED = re.compile(r":(\d+):(\d+): .*?\[(E[0-9]-[0-9]{3})\] ?(.*)")
DIAG_PLAIN = re.compile(r"\[(E[0-9]-[0-9]{3})\] ?(.*)")


def first_diagnostic(text):
    """取首条结构化诊断：码、行列、摘要。清单层的失败没有行列，故列可缺。

    路径前缀不进摘要，产物才可复现。
    """
    hit = DIAG_LOCATED.search(text)
    if hit:
        line, col, code, message = hit.groups()
        return code, line, col, message.strip()
    hit = DIAG_PLAIN.search(text)
    if hit:
        code, message = hit.groups()
        return code, "", "", message.strip()
    return "", "", "", ""


def attribute(leg, code):
    """按首条诊断的域段归因：E1/E2 语法，E3/E4/E5 语义，腿本身定性其余两种。"""
    if leg == "check":
        if code[:2] in ("E1", "E2"):
            return "语法"
        return "语义" if code else "待核"
    return "降载" if leg == "lower" else "发射"


# 归因按修复落点判：解析器不认的写法无论报在语法期还是语义期，都归缺语法构造。
SYMBOL_CODES = ("E3-001", "E3-002", "E3-003")

SITES = (
    ("无效的顶级声明", "缺语法构造", "顶级声明分派"),
    ("缺少参数名", "缺语法构造", "形参位：self / own"),
    ("实际得到?", "缺语法构造", "类型注解的前置 ?"),
    ("实际得到=", "缺语法构造", "元组元素的标签位"),
    ("未定义名字：outer", "缺语法构造", "标签控制流：标签位未进解析面"),
    ("未定义名字：Optional", "缺符号", "值位内建名：类型名作限定构造"),
    ("未定义名字：Error", "缺符号", "值位内建名：内建错误构造器"),
    ("未定义名字：joinAll", "缺符号", "值位内建名：并发自由函数"),
    ("未定义名字：joinWithin", "缺符号", "值位内建名：并发自由函数"),
    ("类型未声明：T", "缺符号", "类型参数注册"),
    ("未定义名字：句柄", "缺判定", "对象字段裸名"),
    ("跳出或继续", "缺判定", "控制流判定"),
    ("成员不存在", "缺判定", "成员查找"),
    ("实参类型不匹配", "缺判定", "函数类型可赋值性"),
    ("空返回带值", "缺判定", "跨文件签名装配"),
    ("缺少实参标签", "缺判定", "标签面：声明补 `_` 前缀"),
)


def attribute_kind(leg, code, summary):
    """三类归因按修复落点判，不按诊断码域段。

    夹具未就绪单列待核，不让它混进语言缺口。
    """
    if leg == "lower":
        return ("降载缺口", "-")
    if leg == "emit":
        return ("发射缺口", "-")
    if not code:
        return ("待核", "无结构化诊断")
    if code == "E3-011":
        return ("待核", "夹具未就绪：需先 build")
    for key, kind, site in SITES:
        if key in summary:
            return (kind, site)
    if code[:2] in ("E1", "E2"):
        return ("缺语法构造", "解析器")
    if code in SYMBOL_CODES:
        return ("缺符号", "符号注册面")
    return ("缺判定", "检查规则")


EXCEPTIONS = OUT / "attribution-exceptions.tsv"


def attribution_exceptions():
    """人工复核的归因例外：只记与规则推断不同的项，条目必须仍在失败集。"""
    table = {}
    if not EXCEPTIONS.is_file():
        return table
    for line in EXCEPTIONS.read_text(encoding="utf-8").splitlines():
        line = line.lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) >= 3:
            table[cols[0]] = (cols[1], cols[2])
    return table


def first_gap(text):
    """取首条缺口：驱动以「缺口」开头逐条列出，取第一条作摘要。"""
    for line in text.splitlines():
        if line.startswith("缺口 "):
            return line[3:].strip()
    return ""


def lower_errors(text):
    """降载错误数：驱动打 `lower-ok 函数数 错误数 空体数 类型错数`，第二个数即错误数。"""
    for line in text.splitlines():
        if line.startswith("lower-ok "):
            cols = line.split()
            if len(cols) >= 3 and cols[2].isdigit():
                return int(cols[2])
    return 0


def programs_table():
    binary = bootstrap_binary()
    overrides = attribution_exceptions()
    entries = example_set.entries(EXAMPLES, PARITY_FIXTURES)
    lines = ["# 程序表：语料逐个过 check / lower / emit。归因按首条诊断的域段，不按措辞。",
             "# 归因列按域段：E1/E2 语法、E3/E4/E5 语义、lower 腿降载、emit 腿发射；无码记待核。",
             "# 归因类列按修复落点：缺符号进注册面，缺判定进检查规则，缺语法构造进解析器。",
             "# 示例违规与夹具未就绪单列，不进三类；例外见 attribution-exceptions.tsv。",
             "# 入口即示例路径本身：单文件与目录都由编译器直接收，脚本不包工作区、不复制源码。",
             "# 由 tools/parity.py --full 生成，勿手改；只许缩小。",
             "程序\t形态\tcheck\tlower\temit\t归因\t归因类\t修复落点\t首条诊断\t摘要"]
    for name, path, shape in entries:
        # 绝对路径：种子按设计可在仓外，相对化到本仓会在那里抛错，且差异只在路径写法。
        root = str(path)
        if shape == "目录":
            # 目录夹具先预备生成模块：翻译归宿主工具，自举只按计划消费生成物。
            # 这里不判红——build 失败时后续 check 腿会报出缺哪个产物，归因指向真因。
            run([host_binary(), "build", root])
        legs = {}
        where = "-"
        summary = "-"
        reason = "通过"
        kind = ("通过", "-")
        for leg in ("check", "lower", "emit"):
            status, out, err = run([binary, leg, root])
            # 四条失败信号：退出码、驱动的 plan / check 失败行、降载错误数、发射缺口。
            failed = status != 0 or "workspace-check-failed" in out or "workspace-plan-failed" in out
            if leg == "lower" and lower_errors(out) > 0:
                failed = True
            if leg == "emit" and "emit-gaps" in out:
                failed = True
            legs[leg] = "fail" if failed else "ok"
            if failed:
                code, line, col, message = first_diagnostic(out + err)
                if leg == "lower" or leg == "emit":
                    message = first_gap(out) or message
                reason = attribute(leg, code)
                where = (f"{code}@{line}:{col}" if line else code) or "-"
                summary = message[:48] or "-"
                kind = attribute_kind(leg, code, summary)
                if name in overrides:
                    kind = overrides[name]
                break
        for leg in ("check", "lower", "emit"):
            legs.setdefault(leg, "-")
        lines.append(
            f"{name}\t{shape}\t{legs['check']}\t{legs['lower']}\t{legs['emit']}\t{reason}"
            f"\t{kind[0]}\t{kind[1]}\t{where}\t{summary}"
        )
    return "\n".join(lines) + "\n"


def execution_entries():
    """执行通道的取样面：与程序表同一条枚举规则，规则本身在 example_set。"""
    return example_set.entries(EXAMPLES, PARITY_FIXTURES)


def run_diagnostic(text):
    """执行通道的首条诊断：运行期码没有行列，只取码与摘要；无码项取首条带 error 的行。"""
    hit = DIAG_PLAIN.search(text)
    if hit:
        code, message = hit.groups()
        return code, message.strip()[:48] or "-"
    for line in text.splitlines():
        if "error" in line.lower():
            return "", line.strip()[:48]
    return "", "-"


def execution_table():
    """执行通道表：examples 逐个过 run，记首条运行期诊断与处置。

    「编得过」与「跑得起来」是两件事：程序表管 check / lower / emit 三腿，本表补第四腿。
    失败行必须在 execution-disposition.tsv 有处置；处置写「通过」而实际变红即拒生成。
    """
    binary = bootstrap_binary()
    decisions = ledger(EXECUTION_DISPOSITION)
    lines = ["# 执行通道表：语料逐个过 run（解释执行）。归因按首条运行期诊断，不按措辞。",
             "# 处置：通过 / 补齐 / 随执行线 / 保留差异；通过行同样登记，供判「原本能跑的又变红」。",
             "# 失败集只许缩小：处置写「通过」的行必须真通过，新失败行必须补处置。",
             "# 由 tools/parity.py --full 重取，勿手改。",
             "程序\t形态\trun\t首条诊断\t摘要\t处置"]
    missing = []
    contradicted = []
    for name, path, shape in execution_entries():
        status, out, err = run([binary, "run", str(path)])
        passed = status == 0
        code, summary = ("", "-") if passed else run_diagnostic(out + err)
        where = code or ("-" if passed else "无码")
        decision = decisions.get(name)
        if decision is None:
            missing.append(name)
            action = "缺处置"
        else:
            action = decision[0]
            if passed and action != "通过":
                contradicted.append(name)
            elif not passed and action == "通过":
                contradicted.append(name)
        lines.append(f"{name}\t{shape}\t{'ok' if passed else 'fail'}\t{where}\t{summary}\t{action}")
    if missing:
        fail(f"执行处置表缺行：{', '.join(missing)}；先跑 run 定位再逐条登记")
        sys.exit(2)
    if contradicted:
        fail(f"执行处置与读数不符：{', '.join(contradicted)} 的处置与实跑结论相反；按读数改处置")
        sys.exit(2)
    names = {name for name, _path, _shape in execution_entries()}
    stale = sorted(key for key in decisions if key not in names)
    if stale:
        fail(f"执行处置表有陈旧行：{', '.join(stale)}；示例已删，处置行同批删")
        sys.exit(2)
    return "\n".join(lines) + "\n"


EXECUTION_ACTIONS = ("通过", "补齐", "随执行线", "保留差异")


def check_execution_file():
    """盘上执行表的自洽校验：不重跑 run，只验处置与读数不矛盾。

    run 一遍要几分钟，进不了每次提交；这条守的是表与处置表被手工改坏的情况。
    """
    path = OUT / "execution.tsv"
    if not path.is_file():
        return True
    decisions = ledger(EXECUTION_DISPOSITION)
    names = set()
    problems = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "程序":
            continue
        name = cols[0]
        names.add(name)
        state = cols[2] if len(cols) > 2 else ""
        action = cols[5] if len(cols) > 5 else ""
        if action not in EXECUTION_ACTIONS:
            problems.append(f"{name} 处置非法：{action or '空'}")
        elif state == "ok" and action != "通过":
            problems.append(f"{name} 已通过，处置仍是 {action}")
        elif state == "fail" and action == "通过":
            problems.append(f"{name} 仍失败，处置却是通过")
        if decisions.get(name, ("",))[0] != action:
            problems.append(f"{name} 处置与 execution-disposition.tsv 不一致")
    stale = sorted(key for key in decisions if key not in names)
    if stale:
        problems.append(f"处置表有陈旧行：{', '.join(stale)}")
    if problems:
        for one in problems:
            fail(one)
        return False
    return True


def check_example_coverage():
    """行集相等：示例增删而程序表或执行表没重取，这里红。

    不重跑编译器：结论是否仍成立由 --full 与三方对照子集各管一段，这条只管「这一行在不在」。
    两张表与示例共用一条枚举规则（example_set），差集因此只有缺行与陈旧行两种。
    """
    expected = {name for name, _path, _shape in execution_entries()}
    problems = []
    for name in ("programs.tsv", "execution.tsv"):
        path = OUT / name
        if not path.is_file():
            problems.append(f"缺 {name}；先跑 python3 tools/parity.py --full")
            continue
        seen = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            cols = line.split("\t")
            if cols[0] == "程序":
                continue
            seen.add(cols[0])
        missing = sorted(expected - seen)
        stale = sorted(seen - expected)
        if missing:
            problems.append(f"{name} 缺行：{', '.join(missing)}；示例已加，表未重取")
        if stale:
            problems.append(f"{name} 陈旧行：{', '.join(stale)}；示例已删，表未重取")
    if problems:
        for one in problems:
            fail(one)
        return False
    return True


def failed_names_from_table(text):
    """从程序表取失败集：归因类不是「通过」的行。"""
    names = set()
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) >= 7 and cols[6] != "通过":
            names.add(cols[0])
    return names


def check_exceptions(failed):
    """例外表只许缩小：条目必须仍在失败集，某条转绿即红并提示删行。"""
    stale = sorted(name for name in attribution_exceptions() if name not in failed)
    if stale:
        fail(f"归因例外已失效：{', '.join(stale)}；删掉 attribution-exceptions.tsv 对应行")
        return False
    return True


# ---------------------------------------------------------------- 入口

def main():
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--check", action="store_true", help="只校验盘上产物是否最新")
    parser.add_argument("--full", action="store_true", help="校验时连程序表一起重取")
    args = parser.parse_args()

    commands, host, mine = commands_table()
    channels = channels_table()
    diagnostics = diagnostics_table()
    produced = {
        "commands.tsv": commands,
        "channels.tsv": channels,
        "diagnostics.tsv": diagnostics,
    }
    if args.full or not args.check:
        produced["programs.tsv"] = programs_table()
        produced["execution.tsv"] = execution_table()

    if args.check:
        stale = []
        for name, text in produced.items():
            path = OUT / name
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                stale.append(name)
        if stale:
            fail(f"表已过期：{', '.join(stale)}；重跑 python3 tools/parity.py")
            return 1
        table = OUT / "programs.tsv"
        failed = failed_names_from_table(table.read_text(encoding="utf-8")) if table.is_file() else set()
        if not check_exceptions(failed):
            return 1
        if not check_example_coverage():
            return 1
        if not check_execution_file():
            return 1
        print(f"差异普查通过：{len(produced)} 张静态表与盘上一致，两张运行表的行集与处置自洽")
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in produced.items():
        (OUT / name).write_text(text, encoding="utf-8")

    counts = {}
    for name, text in produced.items():
        body = [line for line in text.splitlines() if not line.startswith("#")]
        rows = max(len(body) - 1, 0)
        counts[name] = rows
    print("差异普查已重取：" + "，".join(f"{name} {rows} 行" for name, rows in counts.items()))
    print(f"宿主命令 {len(host)} 条，自举命令 {len(mine)} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
