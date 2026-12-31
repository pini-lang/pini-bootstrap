#!/usr/bin/env bash
# tools/lsp-nvim-smoke.sh — Neovim 真实客户端冒烟：复制夹具工作区到临时目录，headless 跑全链路。
# 判据：内置 LSP 客户端完成打开、诊断、悬停、补全、签名、跳转、格式化与重命名，输出一行 ok。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
bin="${PINI_LSP_BIN:-$root/.build/release/bin/pini-lsp}"

if [ ! -x "$bin" ]; then
    echo " 行不通  [Neovim 冒烟] 缺产物 $bin；先跑 bash tools/build.sh" >&2
    exit 1
fi
if ! command -v nvim > /dev/null 2>&1; then
    echo " 行不通  [Neovim 冒烟] 缺 nvim 可执行" >&2
    exit 1
fi

work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
# Neovim 打开文件时按真实路径记 URI；工作区根也用同一口径，避免符号链接两侧不一致。
work="$(cd "$work" && pwd -P)" || exit 1
cp -R "$root/fixtures/lsp/workspaces/semantic" "$work/semantic" || exit 1

cat > "$work/semantic/app/src/api/fmt_sample.pini" <<'EOF'
形::func(a: I32,) -> (I32,):
    return a+1
EOF
cat > "$work/semantic/app/src/api/diag_sample.pini" <<'EOF'
; 诊断样品：字符串塞进整数触发语义错误码。
坏::func() -> (I32,):
    let 数: I32 = "文本"
    return 数
EOF

if ! PINI_LSP_BIN="$bin" PINI_LSP_WORKSPACE="$work/semantic" \
    nvim --headless -u NONE -l "$root/tools/lsp-nvim-smoke.lua"; then
    echo " 行不通  [Neovim 冒烟] 全链路判据未过" >&2
    exit 1
fi
exit 0
