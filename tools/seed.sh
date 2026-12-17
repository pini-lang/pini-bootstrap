#!/usr/bin/env bash
# tools/seed.sh — 宿主种子的唯一定位点：按 seed/pin.toml 取回并构建，导出三件事。
# 构建、测试、自洽、门禁与 CI 都引用这里；PINI_SEED_ROOT 已指认检出时不再克隆，缺产物才构建。
# 缺省检出在仓外：种子放进仓内会被「扫整棵树」的判据吃进去，测试读数与结论都会变。

seed_field() {
    python3 - "$1" "$2" <<'PY'
import sys
import tomllib
with open(sys.argv[1], "rb") as handle:
    print(tomllib.load(handle)["seed"][sys.argv[2]])
PY
}

seed_runtime() {
    local dir="$1" name
    for name in libPiniRuntime.dylib libPiniRuntime.so; do
        if [ -f "$dir/.build/release/$name" ]; then
            printf '%s\n' "$dir/.build/release/$name"
            return 0
        fi
    done
    echo " 行不通  [种子] 缺 $dir/.build/release/libPiniRuntime.{dylib,so}" >&2
    return 1
}

seed_ensure() {
    local root manifest repo rev dir managed=1 fetched=0 stamp
    root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
    manifest="$root/seed/pin.toml"
    if [ ! -f "$manifest" ]; then
        echo " 行不通  [种子] 缺 $manifest" >&2
        return 1
    fi
    repo="$(seed_field "$manifest" repo)" || return 1
    rev="$(seed_field "$manifest" rev)" || return 1
    if [ -n "${PINI_SEED_ROOT:-}" ]; then
        dir="$PINI_SEED_ROOT"
        managed=0
    else
        dir="${PINI_SEED_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/pini-bootstrap/seed/pini-swift}"
        managed=1
    fi

    if [ "$managed" -eq 1 ]; then
        if [ ! -d "$dir/.git" ]; then
            mkdir -p "$(dirname "$dir")" || return 1
            git init -q "$dir" || return 1
            git -C "$dir" remote add origin "$repo" || return 1
        fi
        if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$rev" ]; then
            if ! git -C "$dir" fetch --depth 1 origin "$rev"; then
                echo " 行不通  [种子] 取不回 ${rev}；查网络与 ${repo}" >&2
                return 1
            fi
            git -C "$dir" checkout -q FETCH_HEAD || return 1
            fetched=1
        fi
    fi

    # 戳记只在构建成功后写：失败或中断都不留戳，下一轮据此重建，不静默复用旧产物。
    stamp="$dir/.build/seed.stamp"
    if [ "$fetched" -eq 1 ] || [ ! -x "$dir/.build/release/pini" ] || [ "$(cat "$stamp" 2>/dev/null)" != "$rev" ]; then
        echo "种子构建中：${dir}（首次或换提交后要几分钟）" >&2
        rm -f "$stamp"
        # 换提交时 C 模块的头可能新增符号，而显式模块缓存只看模块映射内容：
        # umbrella 目录映射没变就复用旧 PCM，新符号找不到。先清掉这两处缓存再构建。
        rm -rf "$dir/.build/out/ModuleCache.noindex" \
            "$dir/.build/out/Intermediates.noindex/SwiftExplicitPrecompiledModules"
        if ! ( cd "$dir" && swift build -c release --disable-sandbox ); then
            echo " 行不通  [种子] 构建失败；先在该目录手工 swift build 看报错" >&2
            return 1
        fi
        # 检出会刷新源码时间戳；产物内容没变时 Swift 不重链，把产物的时间戳对齐到本轮构建。
        touch "$dir/.build/release/pini" || return 1
        mkdir -p "$dir/.build" && printf '%s\n' "$rev" > "$stamp" || return 1
    fi

    PINI_SEED_ROOT="$dir"
    PINI_HOST_BIN="$dir/.build/release/pini"
    PINI_RUNTIME_LIB="$(seed_runtime "$dir")" || return 1
    export PINI_SEED_ROOT PINI_HOST_BIN PINI_RUNTIME_LIB
    return 0
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    seed_ensure || exit 1
    printf '种子 %s\n宿主 %s\n运行时 %s\n' "$PINI_SEED_ROOT" "$PINI_HOST_BIN" "$PINI_RUNTIME_LIB"
fi
