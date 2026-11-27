#!/usr/bin/env python3
"""让可执行按自身位置找运行时库：把指向构建目录的绝对 rpath 换成本产物的相对 rpath。

构建树里产物靠一条指向 `.build/release` 的绝对 rpath 过日子，拷到别处就加载不到库；
那条绝对路径还会把构建机的目录写进字节，摘要因此没法跨机比对。相对写法随平台：
macOS 是 `@loader_path`，ELF 是 `$ORIGIN`；两条布局都覆盖——库在 `bin/` 上一级，或在 `lib/` 下。

幂等，可重复跑。工具缺失（Linux 上的 patchelf）退 2，调用方据此决定告警还是失败。
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# 相对 rpath 候选：库在 `bin/` 上一级，或在上一级的 `lib/` 下。
LAYOUTS = ("..", "../lib")
# 构建树里的绝对 rpath 长这样；它把构建机目录写死进产物，搬走即失效。
BUILD_SUFFIX = "/.build/release"


def entries():
    """本平台的两条相对 rpath，写法随平台。"""
    if sys.platform == "darwin":
        return ["@loader_path/" + one for one in LAYOUTS]
    return ["$ORIGIN/" + one for one in LAYOUTS]


def read_rpaths(binary, tool):
    """读现有 rpath；没有则答空表。列 load command 归 otool，改归 install_name_tool。"""
    if sys.platform == "darwin":
        out = subprocess.run(["otool", "-l", str(binary)], capture_output=True, text=True, check=True)
        found = []
        for line in out.stdout.splitlines():
            stripped = line.strip()
            if stripped.startswith("path "):
                found.append(stripped[len("path "):].split(" (offset")[0])
        return found
    out = subprocess.run([tool, "--print-rpath", str(binary)], capture_output=True, text=True)
    if out.returncode != 0:
        return []
    return [one for one in out.stdout.strip().split(":") if one]


def write_rpaths(binary, tool, stale, wanted):
    """删掉构建目录的绝对条目，补上相对条目；ELF 没有逐条删除，整体重写。"""
    if sys.platform == "darwin":
        for one in stale:
            subprocess.run([tool, "-delete_rpath", one, str(binary)], check=True,
                           capture_output=True, text=True)
        for one in wanted:
            subprocess.run([tool, "-add_rpath", one, str(binary)], check=True,
                           capture_output=True, text=True)
        return
    kept = [one for one in read_rpaths(binary, tool) if one not in stale]
    subprocess.run([tool, "--set-rpath", ":".join(kept + wanted), str(binary)], check=True,
                   capture_output=True, text=True)


def relocate(binary):
    """返回（补上的条目, 问题）；两者都空即本来就合格。"""
    tool = "install_name_tool" if sys.platform == "darwin" else "patchelf"
    if shutil.which(tool) is None:
        return [], "缺 " + tool
    if not Path(binary).is_file():
        return [], "缺产物 " + str(binary)
    have = read_rpaths(binary, tool)
    stale = [one for one in have if one.endswith(BUILD_SUFFIX)]
    wanted = [one for one in entries() if one not in have]
    if not stale and not wanted:
        return [], ""
    write_rpaths(binary, tool, stale, wanted)
    return wanted or ["（仅删绝对条目）"], ""


def main():
    parser = argparse.ArgumentParser(description="把构建目录的绝对 rpath 换成本产物的相对 rpath")
    parser.add_argument("binary", help="要处理的可执行文件")
    parser.add_argument("--quiet", action="store_true", help="合格时不打印")
    args = parser.parse_args()
    added, problem = relocate(args.binary)
    if problem:
        print(" 注意  [搬运] " + problem + "；本机开发不受影响，发布物必须补上", file=sys.stderr)
        return 2
    if added and not args.quiet:
        print(" 完成  [搬运] 相对 rpath 已就位 " + " ".join(added))
    elif not args.quiet:
        print(" 完成  [搬运] 相对 rpath 本来就对")
    return 0


if __name__ == "__main__":
    sys.exit(main())
