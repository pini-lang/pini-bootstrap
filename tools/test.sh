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

# 测试通道装标准库：错误构造与读口只在库里，编译器源码自身仍按 --no-stdlib 构建。
# 改标准库会改测试读数，这是预期的 —— 库已是被测面的一部分。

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
cache_dir="$out/cache"

# 工作目录切到工作区根：测试体里的相对路径与宿主通道同基准。
cd "$workspace" || exit 1

# 测试产物缓存：键取编译器产物、测试相关源码与夹具内容及参数；命中直接跑旧二进制，未变输入不重编译。
cache_key=""
if [ "${PINI_TEST_DISABLE_CACHE:-0}" != "1" ]; then
    cache_key="$(python3 - "$pini" "$workspace" "$@" <<'CACHEPY'
import hashlib, os, sys
pini, workspace, args = sys.argv[1], sys.argv[2], sys.argv[3:]
h = hashlib.sha256()
with open(pini, "rb") as f:
    h.update(hashlib.sha256(f.read()).digest())
h.update(("workspace=" + os.path.realpath(workspace) + "\nargs=" + "\x1f".join(args) + "\n").encode())
roots = ["packages", "lsp", "stdlib", "fixtures", "tests"]
files = []
if os.path.isfile(os.path.join(workspace, "pini.toml")):
    files.append("pini.toml")
for rel in roots:
    base = os.path.join(workspace, rel)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in (".build", ".git", "__pycache__"))
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            files.append(os.path.relpath(full, workspace))
for rel in sorted(files):
    full = os.path.join(workspace, rel)
    h.update(rel.encode() + b"\0")
    try:
        with open(full, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except OSError:
        pass
    h.update(b"\0")
print(h.hexdigest())
CACHEPY
)"
    mkdir -p "$cache_dir"
    cached="$cache_dir/$cache_key.bin"
    if [ -x "$cached" ]; then
        "$cached"
        exit $?
    fi
fi

if ! "$pini" test "$workspace" "$@" > "$ll"; then
    if [ -s "$ll" ]; then
        cat "$ll" >&2
    fi
    rm -f "$ll" 2>/dev/null || true
    echo " 行不通  [测试] 清单、语义检查或发射失败；原因见上方诊断" >&2
    exit 1
fi

runtime="$PINI_RUNTIME_LIB"
runtime_dir="$(dirname "$runtime")"
link_args=(-o "$bin" "$ll" -L"$runtime_dir" -lPiniRuntime -Wl,-rpath,"$runtime_dir")
if ! "$clang_bin" "${link_args[@]}" 2>"$ll.err"; then
    cat "$ll.err" >&2
    rm -f "$ll.err" 2>/dev/null || true
    echo " 行不通  [测试] 链接失败；LLVM 文本留在 $ll" >&2
    exit 1
fi
rm -f "$ll.err" 2>/dev/null || true

if [ -n "$cache_key" ]; then
    tmp_bin="$cache_dir/$cache_key.bin.$$"
    if cp "$bin" "$tmp_bin" && mv -f "$tmp_bin" "$cache_dir/$cache_key.bin"; then
        chmod +x "$cache_dir/$cache_key.bin" 2>/dev/null || true
    else
        rm -f "$tmp_bin" 2>/dev/null || true
    fi
fi

"$bin"
exit $?
