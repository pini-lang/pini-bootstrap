#!/usr/bin/env bash
# Linux CI 流水线：环境 → 取种 → 静态门禁 → 构建 → 并流判据；PINI_CI_TIER=build 只到构建冒烟。
# 阶段之间是屏障，阶段内部互不依赖的判据并发跑：先红先停留在阶段粒度。
# 任何一步非零即整体非零，不吞退出码。
set -euo pipefail

# 并流池靠 `wait -n` 收活儿：bash 5.1 起才有，旧版会静默不等待，红绿都不可信。
if [ "${BASH_VERSINFO[0]}" -lt 5 ]; then
    echo " 行不通  [环境] 并流池需要 bash 5.1+，当前 $BASH_VERSION" >&2
    exit 1
fi

cd "$(dirname "$0")/.."
script_start=$(date +%s)

# 档位：push 上只验证构建，用例留本地合并钩子与 PR 档；PR 与手动触发跑全量。
tier="${PINI_CI_TIER:-full}"
case "$tier" in
build | full) ;;
*)
    echo " 行不通  [流水线] PINI_CI_TIER 只认 build / full，实得 $tier" >&2
    exit 1
    ;;
esac

# 并流宽度：判据基本单线程，取 4 与 4 核 runner 对齐；本机多核也不再多开。
pool_width="${PINI_CI_JOBS:-4}"
jobs_dir="$(mktemp -d)"
trap 'rm -rf "$jobs_dir"' EXIT

# 测试分片：片名与包清单都来自外置表，覆盖率由 测试分片门禁 与工作区成员对账。
#  注意  自解析 由 syntax 原生门禁执行，解释器那份是重复，只在该包所在的那一片跳过。
shard_file="$PWD/tools/test-shards.tsv"
shard_names=()
shard_syntax=""
while IFS=$'\t' read -r shard_name shard_pkg shard_note; do
    case "$shard_name" in '' | '#'*) continue ;; esac
    [ "$shard_pkg" = "syntax" ] && shard_syntax="$shard_name"
    case " ${shard_names[*]-} " in
    *" $shard_name "*) ;;
    *) shard_names+=("$shard_name") ;;
    esac
done < "$shard_file"

# 串行阶段：进入打印标题，退出打印用时。并行阶段由 run_task 自己计时。
step_begin() {
    printf '\n=== %s ===\n' "$1"
    STEP_START=$SECONDS
}

step_end() {
    printf '  用时 %ss\n' "$((SECONDS - STEP_START))"
}

# 阶段实现：逐条对应串行版的动作，成败由调用方记录。
run_body() {
    case "$1" in
    "注释门禁")
        bash hooks/comment-lint.sh
        ;;
    "构建口径门禁")
        # 产物路径只认根清单的 profile；自检先证明判据会开火，再读真树。
        python3 tools/host-profile-check.py --self-test
        python3 tools/host-profile-check.py
        ;;
    "诊断表一致性门禁")
        # 码表从种子的 zh 资源生成：两边码集漂移时这里先红，运行时不读 TOML。
        python3 tools/gen-diagnostics-table.py --check
        ;;
    "IR 契约清单门禁")
        # 清单表由种子里的契约生成：契约加了节点而没重新生成时先红。
        python3 tools/gen-ir-contract-table.py --check
        ;;
    "Unicode 数据门禁")
        # 生成物与登记的摘要逐字一致，宿主副本也算在内；判据不读宿主 Python 的 Unicode 数据。
        python3 tools/gen-unicode-tables.py --check
        ;;
    "测试分片门禁")
        # 漏包会让用例无人执行而报告全绿，重包会让同一 target 跑两遍；两条都要开火。
        python3 tools/test-shard-check.py --self-test
        python3 tools/test-shard-check.py
        ;;
    "依赖面门禁")
        # 受限包的直接依赖不得越过语义层；按直接依赖判，闭包上带进来的不算违约。
        python3 tests/architecture/check-deps.py
        ;;
    "格式门禁")
        # 语料已是规范形；豁免表在 tools/fmt-exempt.tsv，拒绝态与语法标本两类都受检，过期即红。
        PINI_BIN="$PINI_HOST_BIN" python3 tools/fmt-gate.py
        ;;
    "测试分片-"*)
        # 片内包清单来自分片表；空片说明表与片名脱节，按失败处理。
        # 加 --list：首行只有驱动的清单面打印；直接发射时首行在链接后的产物里，这里读不到。
        local shard_id="${1#测试分片-}" picked=0
        local -a shard_args=("$PINI_HOST_BIN" test "$PWD" --list)
        while IFS=$'\t' read -r s pkg note; do
            case "$s" in '' | '#'*) continue ;; esac
            [ "$s" = "$shard_id" ] || continue
            shard_args+=("--package=$pkg")
            picked=$((picked + 1))
        done < "$shard_file"
        if [ "$picked" -eq 0 ]; then
            echo " 行不通  [测试分片] $shard_id 没有包" >&2
            return 1
        fi
        # 解释器通道跳过 自解析：它由 syntax 原生门禁执行，落在 syntax 所在的那一片。
        if [ "$shard_id" = "$shard_syntax" ]; then
            shard_args+=(--skip 自解析)
        fi
        # 读数对账：target 数与表里的包数不等，说明 --package 被忽略或某包没了测试目标。
        local out rc=0 targets
        out="$("${shard_args[@]}" 2>&1)" || rc=$?
        printf '%s\n' "$out"
        targets="$(printf '%s\n' "$out" |
            sed -n 's/^测试目标: .*（\([0-9]*\) 个测试 target）$/\1/p' | head -1)"
        if [ "${targets:-}" != "$picked" ]; then
            echo " 行不通  [测试分片] $shard_id 跑了 ${targets:-未知} 个 target，表里是 $picked 个" >&2
            rc=1
        fi
        return "$rc"
        ;;
    "自举测试入口自检")
        # 失败夹具必须红、筛选与跳过必须绿、零命中必须非零：入口自身的判据先开火。
        bash tools/test-gate.sh
        ;;
    "验收语料")
        # 八类共二十六例，逐例驱动宿主与自举；已知跨通道差异在 divergence-baseline.tsv，只许缩小。
        python3 tools/conformance.py
        ;;
    "support 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/support
        ;;
    "unicode 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/unicode
        ;;
    "diagnostics 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/diagnostics
        ;;
    "syntax 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/syntax
        ;;
    "module-loader 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/module-loader
        ;;
    "semantics 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/semantics
        ;;
    "driver 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/driver
        ;;
    "ir 原生测试门禁")
        "$PINI_HOST_BIN" test-llvm packages/ir
        ;;
    *)
        echo " 行不通  [流水线] 未登记的阶段 $1" >&2
        return 1
        ;;
    esac
}

# 单个阶段：日志与耗时各写自己那份，池按声明顺序回放，读法与串行一致。
run_task() {
    local name="$1"
    (
        set -e
        start=$SECONDS
        trap 'code=$?; if [ "$code" -eq 0 ]; then printf "  用时 %ss\n" "$((SECONDS - start))"; else printf " 行不通  [%s] 用时 %ss\n" "$name" "$((SECONDS - start))"; fi' EXIT
        printf '\n=== %s ===\n' "$name"
        run_body "$name"
    )
}

# 池：按宽度并发，全部结束后按声明顺序回放日志；任一失败即池失败。
run_pool() {
    local width="$1"
    shift
    local -a names=("$@")
    local index=0 running=0 failed=0 slot
    while [ "$index" -lt "${#names[@]}" ] || [ "$running" -gt 0 ]; do
        while [ "$running" -lt "$width" ] && [ "$index" -lt "${#names[@]}" ]; do
            slot="$index"
            (
                run_task "${names[$slot]}" >"$jobs_dir/$slot.log" 2>&1
                printf '%s' "$?" >"$jobs_dir/$slot.status"
            ) &
            index=$((index + 1))
            running=$((running + 1))
        done
        if [ "$running" -gt 0 ]; then
            wait -n || true
            running=$((running - 1))
        fi
    done
    for slot in "${!names[@]}"; do
        cat "$jobs_dir/$slot.log"
        if [ "$(cat "$jobs_dir/$slot.status" 2>/dev/null || echo 1)" -ne 0 ]; then
            failed=1
        fi
    done
    return "$failed"
}

step_begin "环境"
# 不以 root 跑：只读文件的权限判据在 root 下恒真，那一条会从「判据」退化成「空判」。
if [ "$(id -u)" -eq 0 ]; then
    echo "不应以 root 运行：权限类判据会失效。请用 --user \$(id -u):\$(id -g) 并设 HOME=/tmp。" >&2
    exit 1
fi
swift --version
printf 'clang: %s\n' "$(command -v clang || echo 缺失)"
printf 'lli:   %s\n' "$(command -v lli || echo 缺失)"
printf 'python3: %s\n' "$(python3 --version 2>&1)"
# 缺 LLVM 即失败：本地缺了可跳过，CI 缺了会让「全绿」与「这批根本没跑」长得一样。
export PINI_REQUIRE_TOOLCHAIN=1
# 版本自检：声明件与镜像装到的 LLVM 须同支线，补丁号只打印；不符即停在这里。
python3 tools/llvm-version-check.py
step_end

step_begin "取种"
# 宿主按 seed/pin.toml 的提交取回并构建；已就位时只做核对，不重复编译。
. "$PWD/tools/seed.sh"
seed_ensure
printf '种子提交 %s\n' "$(git -C "$PINI_SEED_ROOT" rev-parse HEAD)"
step_end

step_begin "静态门禁（7 项并发）"
static_tasks=(
    "注释门禁"
    "构建口径门禁"
    "诊断表一致性门禁"
    "IR 契约清单门禁"
    "Unicode 数据门禁"
    "测试分片门禁"
    "依赖面门禁"
)
if ! run_pool 7 "${static_tasks[@]}"; then
    step_end
    echo " 行不通  [流水线] 静态门禁未通过，构建不再开始" >&2
    exit 1
fi
step_end

step_begin "构建（自举工作区）"
bash tools/build.sh
step_end

step_begin "冒烟（产物能启动并认领工作区）"
if ! out="$(./.build/release/bin/pini)"; then
    step_end
    echo " 行不通  [流水线] 自举产物启动失败" >&2
    exit 1
fi
case "$out" in
"workspace-ok "*" true") ;;
*)
    step_end
    echo "工作区产物输出不符：$out" >&2
    exit 1
    ;;
esac
printf '%s\n' "$out"
step_end

if [ "$tier" = "build" ]; then
    printf '\n=== 全绿（%s 档，总耗时 %ss）===\n' "$tier" "$(( $(date +%s) - script_start ))"
    exit 0
fi

# 片名读不出来就等于整批用例漏跑；静态门禁已对过账，这里再显式断一次。
if [ "${#shard_names[@]}" -eq 0 ]; then
    echo " 行不通  [流水线] 分片表读不出片名，测试会整批漏跑" >&2
    exit 1
fi
full_tasks=()
for shard_name in "${shard_names[@]}"; do
    full_tasks+=("测试分片-$shard_name")
done
full_tasks+=(
    "自举测试入口自检"
    "验收语料"
    "格式门禁"
    "semantics 原生测试门禁"
    "syntax 原生测试门禁"
    "ir 原生测试门禁"
    "driver 原生测试门禁"
    "module-loader 原生测试门禁"
    "diagnostics 原生测试门禁"
    "support 原生测试门禁"
    "unicode 原生测试门禁"
)
step_begin "并流判据（${#full_tasks[@]} 项）"
if ! run_pool "$pool_width" "${full_tasks[@]}"; then
    step_end
    echo " 行不通  [流水线] 有阶段未通过，见各段末尾的标记" >&2
    exit 1
fi
step_end

printf '\n=== 全绿（%s 档，总耗时 %ss）===\n' "$tier" "$(( $(date +%s) - script_start ))"
