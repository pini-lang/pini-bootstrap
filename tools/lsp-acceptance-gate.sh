#!/usr/bin/env bash
# tools/lsp-acceptance-gate.sh — 验收门禁：读数脚本硬判据 + Neovim 夹具与自举仓代表文件全链路冒烟。
# 冷索引与自举仓冒烟均为分钟级，不进默认并流门禁；本脚本作为验收/回归复核入口逐项开火。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
bin="${PINI_LSP_BIN:-$root/.build/release/bin/pini-lsp}"

if [ ! -x "$bin" ]; then
    echo " 行不通  [验收门禁] 缺产物 $bin；先跑 bash tools/build.sh" >&2
    exit 1
fi
if ! command -v nvim > /dev/null 2>&1; then
    echo " 行不通  [验收门禁] 缺 nvim 可执行" >&2
    exit 1
fi

out="${PINI_ACCEPTANCE_OUT:-$root/.build/release/lsp-acceptance.json}"
mkdir -p "$(dirname "$out")" || exit 1
if ! python3 "$root/tools/lsp-acceptance.py" --check --out "$out" > "$out.stdout" 2> "$out.stderr"; then
    cat "$out.stderr" >&2
    echo " 行不通  [验收门禁] 读数硬判据未过；读数见 $out" >&2
    exit 1
fi
echo " 完成  [验收门禁] 读数硬判据通过：$out"

if ! bash "$root/tools/lsp-nvim-smoke.sh"; then
    echo " 行不通  [验收门禁] Neovim 夹具全链路冒烟未过" >&2
    exit 1
fi
echo " 完成  [验收门禁] Neovim 夹具全链路冒烟通过"

if ! bash "$root/tools/lsp-nvim-self-smoke.sh"; then
    echo " 行不通  [验收门禁] Neovim 自举仓代表文件全链路冒烟未过" >&2
    exit 1
fi
echo " 完成  [验收门禁] Neovim 自举仓代表文件全链路冒烟通过"
exit 0
