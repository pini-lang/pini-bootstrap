#!/usr/bin/env bash
# tools/install.sh — 把自产产物装到一个前缀：<prefix>/bin/{pini,pini-lsp}、<prefix>/lib/libPiniRuntime 与 <prefix>/stdlib。
# 装的是构建树里的现成产物，不重新构建；要重新构建先跑 tools/build.sh。
# 装完当场冒烟，并在清空环境变量、离开仓库目录的条件下验证它不靠构建树。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
prefix="${PINI_PREFIX:-$HOME/.local}"

while [ $# -gt 0 ]; do
    case "$1" in
        --prefix)
            if [ $# -lt 2 ]; then
                echo " 行不通  [安装] --prefix 缺参数" >&2
                exit 2
            fi
            prefix="$2"
            shift 2
            ;;
        --prefix=*)
            prefix="${1#*=}"
            shift
            ;;
        -h|--help)
            printf '用法: bash tools/install.sh [--prefix <目录>]\n'
            printf '缺省前缀取 PINI_PREFIX，其次 %s\n' "$HOME/.local"
            exit 0
            ;;
        *)
            echo " 行不通  [安装] 未知参数 $1" >&2
            exit 2
            ;;
    esac
done

binary="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini}"
lsp_binary="${PINI_BOOTSTRAP_LSP_BIN:-$root/.build/release/bin/pini-lsp}"
if [ ! -x "$binary" ]; then
    echo " 行不通  [安装] 缺产物 $binary；先跑 bash tools/build.sh" >&2
    exit 1
fi
if [ ! -x "$lsp_binary" ]; then
    echo " 行不通  [安装] 缺产物 $lsp_binary；先跑 bash tools/build.sh" >&2
    exit 1
fi

lib="${PINI_RUNTIME_LIB:-}"
if [ -z "$lib" ]; then
    for candidate in "$root/.build/release/libPiniRuntime.dylib" "$root/.build/release/libPiniRuntime.so"; do
        if [ -f "$candidate" ]; then
            lib="$candidate"
            break
        fi
    done
fi
if [ -z "$lib" ] || [ ! -f "$lib" ]; then
    echo " 行不通  [安装] 缺运行时库；先跑 bash tools/seed.sh 并构建" >&2
    exit 1
fi

mkdir -p "$prefix/bin" "$prefix/lib" || exit 1
# 复制而非链接：装到别处的东西不能靠构建树活着；-L 解掉构建树里那份软链。
# 先写临时文件再改名：原地覆盖会复用 inode，macOS 按 inode 缓存的签名校验会判「页无效」。
install_file() {
    local src="$1" dest="$2" tmp
    tmp="$(dirname "$dest")/.$(basename "$dest").install.$$"
    cp -L "$src" "$tmp" || return 1
    chmod 755 "$tmp" || return 1
    mv -f "$tmp" "$dest"
}
install_file "$binary" "$prefix/bin/pini" || exit 1
install_file "$lsp_binary" "$prefix/bin/pini-lsp" || exit 1
install_file "$lib" "$prefix/lib/$(basename "$lib")" || exit 1

# 标准库随编译器落位：装好的 pini 从自己的目录上溯找它，不依赖调用方的工作目录。
stdlib="$root/stdlib"
if [ ! -f "$stdlib/pini.toml" ]; then
    echo " 行不通  [安装] 缺标准库源 $stdlib" >&2
    exit 1
fi
mkdir -p "$prefix/stdlib" || exit 1
cp -R "$stdlib/." "$prefix/stdlib/" || exit 1
# 编译器源码摘要随产物落位：LSP 磁盘缓存身份按它换版本，读不到时不认作同一编译器。
stamp="$root/.build/release/sources.sha256"
if [ -f "$stamp" ]; then
    mkdir -p "$prefix/lib/pini" || exit 1
    cp "$stamp" "$prefix/lib/pini/sources.sha256" || exit 1
fi

for product in "$prefix/bin/pini" "$prefix/bin/pini-lsp"; do
    if ! python3 "$root/tools/relocate-rpath.py" --quiet "$product"; then
        echo " 注意  [安装] 没补上相对 rpath；换机后可能加载不到库" >&2
    fi
done

# 冒烟一律在临时目录、清空三个种子变量：产物一旦依赖构建树，这里就会露。
work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
printf 'main::func() -> ():\n    print("install-ok")\n    return\n' > "$work/hello.pini"

run_clean() {
    ( cd "$work" && env -u PINI_RUNTIME_LIB -u PINI_HOST_BIN -u PINI_SEED_ROOT "$@" )
}

version="$(run_clean "$prefix/bin/pini" version 2>&1)" || {
    echo " 行不通  [安装] 装好的 pini 起不来：$version" >&2
    exit 1
}
lsp_version="$(run_clean "$prefix/bin/pini-lsp" --version 2>&1)" || {
    echo " 行不通  [安装] 装好的 pini-lsp 起不来：$lsp_version" >&2
    exit 1
}
if [ "$lsp_version" != "$version" ]; then
    echo " 行不通  [安装] 两件产物版本不一致：$lsp_version ≠ $version" >&2
    exit 1
fi
greeted="$(run_clean "$prefix/bin/pini" compile "$work/hello.pini" 2>&1)" || {
    echo " 行不通  [安装] 装好的 pini 编不了程序：$greeted" >&2
    exit 1
}
if [ "$greeted" != "install-ok" ]; then
    echo " 行不通  [安装] 样例输出不符：$greeted" >&2
    exit 1
fi

digest="$(shasum -a 256 "$prefix/bin/pini" | awk '{print $1}')"
printf ' 完成  [安装] %s\n' "$prefix/bin/pini"
printf '       语言服务 %s\n' "$prefix/bin/pini-lsp"
printf '       运行时 %s\n' "$prefix/lib/$(basename "$lib")"
printf '       标准库 %s\n' "$prefix/stdlib"
printf '       %s · %s 字节 · %s\n' "$version" "$(wc -c < "$prefix/bin/pini" | tr -d ' ')" "$digest"
printf '       把 %s 加进 PATH 即可用 pini\n' "$prefix/bin"
