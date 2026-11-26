#!/usr/bin/env bash
# tools/test.sh — 自举测试入口：`test` 走解释通道，装配、发现、选择、执行与报告都由驱动做。
# 位置参数：工作区根（缺省 bootstrap），其后参数原样交给驱动（--filter/--skip/--list）。
# 退出码是唯一判据：清单错、装配错与测试失败都非零，不吞。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
cd "$root" || exit 1
. "$root/tools/seed.sh"
seed_ensure || exit 1

workspace="${1:-$root}"
if [ "$#" -gt 0 ]; then
    shift
fi

pini="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini-bootstrap}"
if [ ! -x "$pini" ]; then
    echo " 行不通  [测试] 缺 $pini；先 bash tools/build.sh" >&2
    exit 1
fi

# 编译器自身工作区关装配：改标准库不该触发编译器重建，读数也不该随库内容漂移。
# 其余工作区保持默认（装），与用户构建同一条路径。
if [ "$workspace" = "$root" ]; then
    set -- --no-stdlib "$@"
fi

# 工作目录切到工作区根：测试体里的相对路径与宿主通道同基准。
cd "$workspace" || exit 1
"$pini" test "$workspace" "$@"
exit $?
