#!/usr/bin/env bash
# tools/test.sh — 自举测试入口：清单与选择由驱动做，落盘、链接与运行归本脚本。
# 位置参数：工作区根（缺省 bootstrap），其后参数原样交给驱动（--filter/--skip/--target）。
# 退出码是唯一判据：清单错、发射错、链接错与测试失败都非零，不吞。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
cd "$root" || exit 1
. "$root/tools/seed.sh"
seed_ensure || exit 1

workspace="${1:-$root}"
if [ "$#" -gt 0 ]; then
    shift
fi

pini="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini}"
if [ ! -x "$pini" ]; then
    echo " 行不通  [测试] 缺 $pini；先 bash tools/build.sh" >&2
    exit 1
fi

# 编译器自身工作区关装配：改标准库不该触发编译器重建，读数也不该随库内容漂移。
# 其余工作区保持默认（装），与用户构建同一条路径。
if [ "$workspace" = "$root" ]; then
    set -- --no-stdlib "$@"
fi

# 解释通道：执行即出口，不落盘也不链接；退出码由驱动给，脚本只透传。
backend="llvm"
prev=""
for arg in "$@"; do
    if [ "$prev" = "--backend" ]; then
        backend="$arg"
    fi
    case "$arg" in
        --backend=*) backend="${arg#--backend=}" ;;
    esac
    prev="$arg"
done
if [ "$backend" = "eval" ]; then
    "$pini" test "$workspace" "$@"
    exit $?
fi

# 链接走声明支线的 clang：与发射端同一版，换一版解析同一份文本不可比。
clang_bin="$(python3 "$root/tools/llvm_toolchain.py" clang || true)"
if [ -z "$clang_bin" ]; then
    echo " 行不通  [测试] 未找到声明版本的 clang —— 链接无法执行，不等于通过" >&2
    exit 1
fi

# 落点可换：并行跑多份时各给一处，免得同一份 .ll 与可执行文件互相覆盖。
out="${PINI_TEST_OUT:-$root/.build/release/tests}"
if ! mkdir -p "$out"; then
    echo " 行不通  [测试] 无法创建 $out" >&2
    exit 1
fi
ll="$out/workspace.ll"
bin="$out/workspace-tests"

# 工作目录切到工作区根：测试体里的相对路径与宿主通道同基准。
cd "$workspace" || exit 1
if ! "$pini" test "$workspace" "$@" > "$ll"; then
    echo " 行不通  [测试] 清单或发射失败；原因见上一行标准错误" >&2
    exit 1
fi

runtime="$PINI_RUNTIME_LIB"
runtime_dir="$(dirname "$runtime")"
link_args=(-o "$bin" "$ll" -L"$runtime_dir" -lPiniRuntime -Wl,-rpath,"$runtime_dir")
if ! "$clang_bin" "${link_args[@]}"; then
    echo " 行不通  [测试] 链接失败；LLVM 文本留在 $ll" >&2
    exit 1
fi

"$bin"
exit $?
