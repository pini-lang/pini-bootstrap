#!/usr/bin/env python3
"""种子清单门禁：已登记平台上，首代产物摘要必须与 seed/bin.toml 一致。

三条判据：清单 rev 等于 seed/pin.toml 的 rev；源码摘要相符时才比产物摘要——
源码已变说明那一行描述的是上一版，重登而不判红；未登记的平台跳过，不算失败。
退出码 0 通过或跳过，1 不符，2 环境不满足。
"""

import argparse
import hashlib
import platform
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "seed" / "bin.toml"
PIN = ROOT / "seed" / "pin.toml"
STAMP = ROOT / ".build" / "release" / "sources.sha256"
BINARY = ROOT / ".build" / "release" / "bin" / "pini"
LSP_BINARY = ROOT / ".build" / "release" / "bin" / "pini-lsp"


def triple():
    """平台三元组：与清单写法对齐，Linux 的 x86_64 记作 amd64。"""
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "darwin":
        return machine + "-apple-macosx"
    if system == "linux":
        return "linux-" + ("amd64" if machine in ("x86_64", "amd64") else machine)
    return machine + "-" + system


def digest_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(manifest, pin_rev, sources, binary, triple_name, section="bin"):
    """返回（问题列表, 跳过原因）：问题非空即红，跳过原因非空即本平台不适用。"""
    row = manifest.get(section, {}).get(triple_name)
    if row is None:
        return [], "未登记 " + section + " " + triple_name
    if row.get("rev") != pin_rev:
        return ["rev 与 seed/pin.toml 不符：" + str(row.get("rev")) + " ≠ " + pin_rev], ""
    if row.get("sources") != sources:
        return [], "源码已变（" + sources[:8] + " ≠ 清单 " + str(row.get("sources"))[:8] + "），摘要待重登"
    if not Path(binary).exists():
        return ["缺产物 " + str(binary)], ""
    problems = []
    actual = digest_of(Path(binary))
    if row.get("sha256") != actual:
        problems.append("sha256 不符：" + actual + " ≠ 清单 " + str(row.get("sha256")))
    size = Path(binary).stat().st_size
    if row.get("size") != size:
        problems.append("大小不符：" + str(size) + " ≠ 清单 " + str(row.get("size")))
    return problems, ""


def self_test():
    """自检：摘要不符必须红，相符必须绿，未登记必须跳过。"""
    with tempfile.TemporaryDirectory() as work:
        binary = Path(work) / "bin"
        binary.write_bytes(b"seed")
        sources = "abcd"
        base = {"rev": "r1", "sources": sources, "sha256": digest_of(binary), "size": 4}
        manifest = {"bin": {"probe": dict(base)}}
        if verify(manifest, "r1", sources, binary, "probe")[0]:
            print(" 行不通  [种子清单] 自检：相符的清单被判红", file=sys.stderr)
            return 1
        broken = {"bin": {"probe": dict(base, sha256="0" * 64)}}
        if not verify(broken, "r1", sources, binary, "probe")[0]:
            print(" 行不通  [种子清单] 自检：错的摘要没被判红", file=sys.stderr)
            return 1
        if verify(manifest, "r2", sources, binary, "probe")[0] == []:
            print(" 行不通  [种子清单] 自检：rev 不符没被判红", file=sys.stderr)
            return 1
        if verify(manifest, "r1", "ffff", binary, "probe")[1] == "":
            print(" 行不通  [种子清单] 自检：源码已变没被跳过", file=sys.stderr)
            return 1
    print(" 完成  种子清单自检通过")
    return 0


def main():
    parser = argparse.ArgumentParser(description="核对首代产物摘要与 seed/bin.toml")
    parser.add_argument("--self-test", action="store_true", help="先证明判据会开火")
    parser.add_argument("--print-triple", action="store_true", help="只打印本机三元组，供打包脚本取")
    args = parser.parse_args()
    if args.print_triple:
        print(triple())
        return 0
    if args.self_test:
        return self_test()
    if not MANIFEST.is_file() or not PIN.is_file():
        print(" 行不通  [种子清单] 缺 seed/bin.toml 或 seed/pin.toml", file=sys.stderr)
        return 2
    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    pin_rev = tomllib.loads(PIN.read_text(encoding="utf-8"))["seed"]["rev"]
    if not STAMP.is_file():
        print(" 行不通  [种子清单] 缺 " + str(STAMP) + "；先 bash tools/build.sh", file=sys.stderr)
        return 2
    sources = STAMP.read_text(encoding="utf-8").strip()
    problems = []
    skipped = []
    for section, binary in (("bin", BINARY), ("lsp", LSP_BINARY)):
        found, skip = verify(manifest, pin_rev, sources, binary, triple(), section)
        problems.extend(found)
        if skip:
            skipped.append(skip)
    if problems:
        for one in problems:
            print(" 行不通  [种子清单] " + one, file=sys.stderr)
        return 1
    if skipped:
        for one in skipped:
            print(" 跳过  [种子清单] " + one)
        return 0
    print(" 完成  种子清单一致：" + triple())
    return 0


if __name__ == "__main__":
    sys.exit(main())
