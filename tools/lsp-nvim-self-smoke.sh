#!/usr/bin/env bash
# tools/lsp-nvim-self-smoke.sh — Neovim 真实客户端在自举仓代表文件上的全链路冒烟。
# 复制自举仓到临时目录（不带 .build 与 .git），先冷跑打开/降级/后台索引/语义能力/格式/重命名，
# 再起第二个 Neovim 进程不重建直接走磁盘缓存回符号、定义与引用；任一判据不符非零退出。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
bin="${PINI_LSP_BIN:-$root/.build/release/bin/pini-lsp}"

if [ ! -x "$bin" ]; then
    echo " 行不通  [Neovim 自举冒烟] 缺产物 $bin；先跑 bash tools/build.sh" >&2
    exit 1
fi
if ! command -v nvim > /dev/null 2>&1; then
    echo " 行不通  [Neovim 自举冒烟] 缺 nvim 可执行" >&2
    exit 1
fi

work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
work="$(cd "$work" && pwd -P)" || exit 1
mkdir -p "$work/self" || exit 1
for item in pini.toml packages lsp stdlib fixtures; do
    cp -R "$root/$item" "$work/self/" || exit 1
done

cat > "$work/self/lsp/src/api/acceptance_fmt.pini" <<'EOF'
形::func(a: I32,) -> (I32,):
    return a+1
EOF
cat > "$work/self/lsp/src/api/acceptance_diag.pini" <<'EOF'
; 诊断样品：字符串塞进整数触发语义错误码。
坏::func() -> (I32,):
    let 数: I32 = "文本"
    return 数
EOF

if ! PINI_LSP_BIN="$bin" PINI_LSP_WORKSPACE="$work/self" PINI_NVIM_SELF_PHASE=cold \
    nvim --headless -u NONE -l "$root/tools/lsp-nvim-self-smoke.lua"; then
    echo " 行不通  [Neovim 自举冒烟] 冷阶段全链路判据未过" >&2
    exit 1
fi
if ! PINI_LSP_BIN="$bin" PINI_LSP_WORKSPACE="$work/self" PINI_NVIM_SELF_PHASE=cache \
    nvim --headless -u NONE -l "$root/tools/lsp-nvim-self-smoke.lua"; then
    echo " 行不通  [Neovim 自举冒烟] 缓存阶段判据未过" >&2
    exit 1
fi
exit 0
