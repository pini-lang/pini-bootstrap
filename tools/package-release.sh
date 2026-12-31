#!/usr/bin/env bash
# tools/package-release.sh — 把产物打成发布包，并吐出可直接粘进 seed/bin.toml 的片段。
# 包内布局 pini-<三元组>/{bin/pini,bin/pini-lsp,lib/libPiniRuntime.*,stdlib}；摘要是**二进制**的，与清单同口径。
# 相对 rpath 这里是硬要求：补不上就失败，不发一个换机即坏的包。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
out="$root/dist"
# 只借取种脚本的字段读取（rev 与它同源），不触发取种与构建：源进来时只定义函数。
. "$root/tools/seed.sh" || exit 1

while [ $# -gt 0 ]; do
    case "$1" in
        --out)
            if [ $# -lt 2 ]; then
                echo " 行不通  [发布] --out 缺参数" >&2
                exit 2
            fi
            out="$2"
            shift 2
            ;;
        --out=*)
            out="${1#*=}"
            shift
            ;;
        -h|--help)
            printf '用法: bash tools/package-release.sh [--out <目录>]\n'
            printf '缺省输出到 %s\n' "$root/dist"
            exit 0
            ;;
        *)
            echo " 行不通  [发布] 未知参数 $1" >&2
            exit 2
            ;;
    esac
done

binary="$root/.build/release/bin/pini"
lsp_binary="$root/.build/release/bin/pini-lsp"
if [ ! -x "$binary" ]; then
    echo " 行不通  [发布] 缺产物 $binary；先跑 bash tools/build.sh" >&2
    exit 1
fi
if [ ! -x "$lsp_binary" ]; then
    echo " 行不通  [发布] 缺产物 $lsp_binary；先跑 bash tools/build.sh" >&2
    exit 1
fi

lib=""
for candidate in "$root/.build/release/libPiniRuntime.dylib" "$root/.build/release/libPiniRuntime.so"; do
    if [ -f "$candidate" ]; then
        lib="$candidate"
        break
    fi
done
if [ -z "$lib" ]; then
    echo " 行不通  [发布] 缺运行时库；发布包必须自带它" >&2
    exit 1
fi

for product in "$binary" "$lsp_binary"; do
    if ! python3 "$root/tools/relocate-rpath.py" --quiet "$product"; then
        echo " 行不通  [发布] 补不上相对 rpath；这样的包换机即坏，不发" >&2
        exit 1
    fi
done

triple="$(python3 "$root/tools/seed-bin-check.py" --print-triple)" || exit 1
if [ -z "$triple" ]; then
    echo " 行不通  [发布] 判不出平台三元组" >&2
    exit 1
fi

stage="$root/.build/release/pkg/pini-$triple"
rm -rf "$stage" || exit 1
mkdir -p "$stage/bin" "$stage/lib" || exit 1
cp "$binary" "$stage/bin/pini" || exit 1
cp "$lsp_binary" "$stage/bin/pini-lsp" || exit 1
cp -L "$lib" "$stage/lib/$(basename "$lib")" || exit 1
cp -R "$root/stdlib" "$stage/stdlib" || exit 1
chmod 755 "$stage/bin/pini" "$stage/bin/pini-lsp" || exit 1

# 打包前先起一次：包里的东西跑不起来，摘要记得再准也没意义。
if ! ( cd "$stage" && env -u PINI_RUNTIME_LIB -u PINI_HOST_BIN -u PINI_SEED_ROOT ./bin/pini version ) >/dev/null; then
    echo " 行不通  [发布] 包内产物起不来；先查相对 rpath 与库是否成对" >&2
    exit 1
fi
lsp_version="$( cd "$stage" && env -u PINI_RUNTIME_LIB -u PINI_HOST_BIN -u PINI_SEED_ROOT ./bin/pini-lsp --version 2>&1 )" || {
    echo " 行不通  [发布] 包内语言服务起不来：$lsp_version" >&2
    exit 1
}
if [ "$lsp_version" != "$( cd "$stage" && env -u PINI_RUNTIME_LIB -u PINI_HOST_BIN -u PINI_SEED_ROOT ./bin/pini version 2>&1 )" ]; then
    echo " 行不通  [发布] 两件产物版本不一致：$lsp_version" >&2
    exit 1
fi

# 再编一个程序：标准库与运行时库都随包落位，包外目录里也要能编译并运行。
smoke="$(mktemp -d)" || exit 1
trap 'rm -rf "$smoke"' EXIT
printf 'main::func() -> ():\n    print("pkg-ok")\n    return\n' > "$smoke/hello.pini"
greeted="$(
    cd "$smoke" && env -u PINI_RUNTIME_LIB -u PINI_HOST_BIN -u PINI_SEED_ROOT "$stage/bin/pini" compile hello.pini 2>&1
)" || {
    echo " 行不通  [发布] 包内编译器编不了程序：$greeted" >&2
    exit 1
}
if [ "$greeted" != "pkg-ok" ]; then
    echo " 行不通  [发布] 包内样例输出不符：$greeted" >&2
    exit 1
fi

mkdir -p "$out" || exit 1
tarball="$out/pini-$triple.tar.gz"
tar -czf "$tarball" -C "$(dirname "$stage")" "pini-$triple" || exit 1

rev="$(seed_field "$root/seed/pin.toml" rev)" || exit 1
sources="$(cat "$root/.build/release/sources.sha256" 2>/dev/null)" || exit 1
if [ -z "$sources" ]; then
    echo " 行不通  [发布] 缺源码摘要；先跑 bash tools/build.sh" >&2
    exit 1
fi
sha="$(shasum -a 256 "$binary" | awk '{print $1}')"
size="$(wc -c < "$binary" | tr -d ' ')"
lsp_sha="$(shasum -a 256 "$lsp_binary" | awk '{print $1}')"
lsp_size="$(wc -c < "$lsp_binary" | tr -d ' ')"

fragment="$out/seed-fragment.toml"
{
    printf '[bin."%s"]\n' "$triple"
    printf 'rev = "%s"\n' "$rev"
    printf 'sources = "%s"\n' "$sources"
    printf 'sha256 = "%s"\n' "$sha"
    printf 'size = %s\n' "$size"
    printf '[lsp."%s"]\n' "$triple"
    printf 'rev = "%s"\n' "$rev"
    printf 'sources = "%s"\n' "$sources"
    printf 'sha256 = "%s"\n' "$lsp_sha"
    printf 'size = %s\n' "$lsp_size"
} > "$fragment" || exit 1

printf ' 完成  [发布] %s（%s 字节）\n' "$tarball" "$(wc -c < "$tarball" | tr -d ' ')"
printf '       包内二进制 %s 字节 · %s\n' "$size" "$sha"
printf '       语言服务 %s 字节 · %s\n' "$lsp_size" "$lsp_sha"
printf '       清单片段 %s\n' "$fragment"
cat "$fragment"
