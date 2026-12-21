#!/usr/bin/env bash
# tools/selfhost.sh — 自洽协议：首代 -> 次代 -> 三代，次代执行同一套门禁与语料。
# 判据：两代门禁与语料报告逐字节相同、计划文本相同；次代再发射整图，文本相同（不动点）。
# 产物两件都纳入：pini 走 driver 闭包、pini-lsp 走 lsp 闭包；这是一次十分钟级的交付判据，不进合并流水线。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
cd "$root" || exit 1
. "$root/tools/seed.sh"
seed_ensure || exit 1

gen1="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini}"
if [ ! -x "$gen1" ]; then
    echo " 行不通  [自洽] 缺首代产物 $gen1；先 bash tools/build.sh" >&2
    exit 1
fi

# 链接走声明支线的 clang：与发射端同一版，换一版解析同一份文本不可比。
clang_bin="$(python3 "$root/tools/llvm_toolchain.py" clang || true)"
if [ -z "$clang_bin" ]; then
    echo " 行不通  [自洽] 未找到声明版本的 clang —— 链接无法执行，不等于通过" >&2
    exit 1
fi

work="$root/.build/tests/selfhost"
if ! mkdir -p "$work"; then
    echo " 行不通  [自洽] 无法创建 $work" >&2
    exit 1
fi

# 共享夹具复位：两代门禁都用 fixtures/test-basic，首代运行会在其中留下 .build 缓存，
# 宿主 check 的通过文案随接口记录是否存在而变；每代开跑前移走缓存，两代输入才一致。
reset_fixture_cache() {
    local target="$root/fixtures/test-basic/.build"
    [ -e "$target" ] || return 0
    mkdir -p "$work/trash" || return 1
    mv "$target" "$work/trash/test-basic-build-$RANDOM" || return 1
}

runtime="$PINI_RUNTIME_LIB"
runtime_dir="$(dirname "$runtime")"
link_args=(-o "$work/gen2" "$work/gen2.ll" -L"$runtime_dir" -lPiniRuntime -Wl,-rpath,"$runtime_dir")
lsp_link_args=(-o "$work/gen2-lsp" "$work/gen2-lsp.ll" -L"$runtime_dir" -lPiniRuntime -Wl,-rpath,"$runtime_dir")

# 便宜的根本前提先查：种子清单、夹具缓存与首代门禁都在秒级到几十秒内出结果；
# 耗时的发射与链接排在它们之后，前提不成立时不会白跑几分钟。
if ! python3 "$root/tools/seed-bin-check.py"; then
    echo " 行不通  [自洽] 首代产物与 seed/bin.toml 不符；先 PINI_FORCE_BUILD=1 bash tools/build.sh" >&2
    exit 1
fi
reset_fixture_cache || exit 1
if ! PINI_BOOTSTRAP_BIN="$gen1" bash "$root/tools/test-gate.sh" > "$work/gate1.txt" 2>&1; then
    echo " 行不通  [自洽] 首代跑门禁自检失败；报告见 $work/gate1.txt" >&2
    exit 1
fi

# 首代发射整图；先两行读数，其后才是 LLVM 文本。工作区有多个可执行入口，按闭包分别发射。
if ! "$gen1" emit "$root" --no-stdlib --closure=driver > "$work/gen2.txt"; then
    echo " 行不通  [自洽] 首代发射整图失败" >&2
    exit 1
fi
tail -n +3 "$work/gen2.txt" > "$work/gen2.ll"
if [ ! -s "$work/gen2.ll" ]; then
    echo " 行不通  [自洽] 首代发射文本为空" >&2
    exit 1
fi

if ! "$gen1" emit "$root" --no-stdlib --closure=lsp > "$work/gen2-lsp.txt"; then
    echo " 行不通  [自洽] 首代发射语言服务失败" >&2
    exit 1
fi
tail -n +3 "$work/gen2-lsp.txt" > "$work/gen2-lsp.ll"
if [ ! -s "$work/gen2-lsp.ll" ]; then
    echo " 行不通  [自洽] 语言服务发射文本为空" >&2
    exit 1
fi

if ! "$clang_bin" "${link_args[@]}"; then
    echo " 行不通  [自洽] 次代链接失败；LLVM 文本留在 $work/gen2.ll" >&2
    exit 1
fi
if ! "$clang_bin" "${lsp_link_args[@]}"; then
    echo " 行不通  [自洽] 语言服务次代链接失败；LLVM 文本留在 $work/gen2-lsp.ll" >&2
    exit 1
fi

# 次代能否启动不单跑冒烟：下面各段都用它执行，启动失败即在那一段报错。

# 次代门禁：首代门禁已先跑过；同一套自检由次代执行，报告逐字节比。
reset_fixture_cache || exit 1
if ! PINI_BOOTSTRAP_BIN="$work/gen2" PINI_BOOTSTRAP_LSP_BIN="$work/gen2-lsp" bash "$root/tools/test-gate.sh" > "$work/gate2.txt" 2>&1; then
    echo " 行不通  [自洽] 次代跑门禁自检失败；报告见 $work/gate2.txt" >&2
    exit 1
fi
if ! cmp -s "$work/gate1.txt" "$work/gate2.txt"; then
    echo " 行不通  [自洽] 两代门禁报告不同；差异见 $work/gate1.txt 与 $work/gate2.txt" >&2
    exit 1
fi

# 计划文本：同一构建脚本夹具两代各出一份，逐字节相同才算计划口径未分叉。
script_fixture="$root/fixtures/build-script"
if ! "$gen1" plan "$script_fixture" > "$work/plan1.txt" 2>&1; then
    echo " 行不通  [自洽] 首代出不了构建计划；报告见 $work/plan1.txt" >&2
    exit 1
fi
if ! "$work/gen2" plan "$script_fixture" > "$work/plan2.txt" 2>&1; then
    echo " 行不通  [自洽] 次代出不了构建计划；报告见 $work/plan2.txt" >&2
    exit 1
fi
if ! cmp -s "$work/plan1.txt" "$work/plan2.txt"; then
    echo " 行不通  [自洽] 两代计划文本不同；差异见 $work/plan1.txt 与 $work/plan2.txt" >&2
    exit 1
fi

# 自产 build 不靠宿主：净化 PATH 后仍退出 0，且构建不在源码树留新文件。
# 构建会改写 .build/release 产物；先备份两件二进制，验完恢复，免得下次自洽被种子清单拦下。
clean_path="/usr/bin:/bin:/usr/sbin:/sbin"
if PATH="$clean_path" command -v pini > /dev/null 2>&1; then
    echo " 行不通  [自洽] 净化 PATH 后仍可见宿主 pini" >&2
    exit 1
fi
mkdir -p "$work/gen1-bin" || exit 1
cp "$root/.build/release/bin/pini" "$work/gen1-bin/pini" || exit 1
cp "$root/.build/release/bin/pini-lsp" "$work/gen1-bin/pini-lsp" || exit 1
git status --porcelain > "$work/status-before.txt"
if ! PATH="$clean_path" "$work/gen2" build "$root" --no-stdlib > "$work/build2.txt" 2>&1; then
    echo " 行不通  [自洽] 次代 build 失败；报告见 $work/build2.txt" >&2
    exit 1
fi
git status --porcelain > "$work/status-after.txt"
if ! cmp -s "$work/status-before.txt" "$work/status-after.txt"; then
    echo " 行不通  [自洽] 次代构建改动了源码树；差异见 $work/status-after.txt" >&2
    exit 1
fi
cp "$work/gen1-bin/pini" "$root/.build/release/bin/pini" || exit 1
cp "$work/gen1-bin/pini-lsp" "$root/.build/release/bin/pini-lsp" || exit 1

# 两代各跑同一份语料，报告逐字节比对；各用一份空工作目录，免得清理上一代残留。
conf_root="$(mktemp -d "$work/conf.XXXXXX")" || exit 1
if ! PINI_BOOTSTRAP_BIN="$gen1" PINI_CONFORMANCE_WORK="$conf_root/gen1" python3 tools/conformance.py > "$work/report1.txt" 2>&1; then
    echo " 行不通  [自洽] 首代跑语料失败；报告见 $work/report1.txt" >&2
    exit 1
fi
if ! PINI_BOOTSTRAP_BIN="$work/gen2" PINI_CONFORMANCE_WORK="$conf_root/gen2" python3 tools/conformance.py > "$work/report2.txt" 2>&1; then
    echo " 行不通  [自洽] 次代跑语料失败；报告见 $work/report2.txt" >&2
    exit 1
fi
if ! cmp -s "$work/report1.txt" "$work/report2.txt"; then
    echo " 行不通  [自洽] 两代语料报告不同；差异见 $work/report1.txt 与 $work/report2.txt" >&2
    exit 1
fi

# 不动点：次代再发射同一工作区，驱动与语言服务两份文本都与首代逐字节相同。
if ! "$work/gen2" emit "$root" --no-stdlib --closure=driver > "$work/gen3.txt"; then
    echo " 行不通  [自洽] 次代发射整图失败" >&2
    exit 1
fi
if ! cmp -s "$work/gen2.txt" "$work/gen3.txt"; then
    echo " 行不通  [自洽] 两代驱动发射文本不同；差异见 $work/gen2.txt 与 $work/gen3.txt" >&2
    exit 1
fi
if ! "$work/gen2" emit "$root" --no-stdlib --closure=lsp > "$work/gen3-lsp.txt"; then
    echo " 行不通  [自洽] 次代发射语言服务失败" >&2
    exit 1
fi
if ! cmp -s "$work/gen2-lsp.txt" "$work/gen3-lsp.txt"; then
    echo " 行不通  [自洽] 两代语言服务发射文本不同；差异见 $work/gen2-lsp.txt 与 $work/gen3-lsp.txt" >&2
    exit 1
fi

printf '自洽通过：两代门禁与语料报告相同 · 计划文本相同 · 驱动与语言服务发射文本相同（%s / %s 字节）\n' "$(wc -c < "$work/gen2.txt" | tr -d ' ')" "$(wc -c < "$work/gen2-lsp.txt" | tr -d ' ')"
exit 0
