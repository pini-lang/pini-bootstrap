#!/usr/bin/env bash
# tools/build.sh — 自举工作区构建入口。
# 临时目录显式落在仓库内：构建期的原子写要求目标同卷可建可删，系统临时目录在受限环境里会被拒。
# 退出码为 0 不等于产物已更新，故构建后回读时间戳与字节数，把「构建成功」变成有证据的结论。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
cd "$root" || exit 1

# 源码未变且产物齐全时直接复用：构建身份与产物落盘摘要一致即跳过整树重发。
if [ "${PINI_FORCE_BUILD:-0}" != "1" ]; then
    unchanged="$(python3 - "$root" <<'STAMP'
import hashlib, os, pathlib, sys
root = pathlib.Path(sys.argv[1])
files = sorted(path for base in (root / "packages", root / "lsp")
               for path in base.rglob("*.pini") if "src" in path.parts)
digest = hashlib.sha256()
for path in files:
    digest.update(path.relative_to(root).as_posix().encode())
    digest.update(b"\0")
    digest.update(path.read_bytes())
    digest.update(b"\0")
want = digest.hexdigest()
stamp = root / ".build" / "release" / "sources.sha256"
binary = root / ".build" / "release" / "bin" / "pini"
lsp_binary = root / ".build" / "release" / "bin" / "pini-lsp"
ok = stamp.is_file() and stamp.read_text().strip() == want
if ok and not (binary.is_file() and lsp_binary.is_file() and os.access(binary, os.X_OK) and os.access(lsp_binary, os.X_OK)):
    ok = False
print("1" if ok else "0")
STAMP
)"
    if [ "$unchanged" = "1" ]; then
        echo "源码未变，跳过构建：$(cat "$root/.build/release/sources.sha256")"
        exit 0
    fi
fi

# 宿主来自种子：按 seed/pin.toml 的提交取回并构建，缺工件由取种脚本报错。
. "$root/tools/seed.sh"
seed_ensure || exit 1
pini="$PINI_HOST_BIN"

tmp="$root/.build/tmp"
if ! mkdir -p "$tmp"; then
    echo " 行不通  [构建] 无法创建临时目录 $tmp" >&2
    exit 1
fi

started="$(date +%s)"
echo "构建开始 $(date '+%Y-%m-%d %H:%M:%S')，临时目录 $tmp"

# 运行时段随种子一起出：产物每次值操作都跨 C ABI 进来，debug 构建慢五倍且产物相同。
echo "运行时段 $PINI_RUNTIME_LIB"

# 编译器自身构建不装标准库：否则改标准库就要重建编译器，自举环里多一道回边。
TMPDIR="$tmp" "$pini" build --no-stdlib "$root"
code=$?
if [ "$code" -ne 0 ]; then
    echo " 行不通  [构建] 退出码 ${code}；产物未验证" >&2
    exit "$code"
fi

# 运行时库随产物落位：自举产物沿构建目录上溯找库，免每次调用都带环境变量。
ln -sfn "$PINI_RUNTIME_LIB" "$root/.build/release/$(basename "$PINI_RUNTIME_LIB")" || exit 1

# 产物要能搬走：首代由种子宿主链接，那条 rpath 指向种子目录，换成本产物的相对 rpath。
# 工具缺失只告警 —— 构建树内照旧能跑，发布脚本会硬性要求补上。
for product in "$root/.build/release/bin/pini" "$root/.build/release/bin/pini-lsp"; do
    python3 "$root/tools/relocate-rpath.py" --quiet "$product" || \
        echo " 注意  [构建] 产物仍带绝对 rpath，只在构建树内可用" >&2
done

# 编译器产物一旦并进标准库，自举链就多一道回边；驱动包出现扩展方法符号即说明没带 --no-stdlib。
guard_ir="$root/.build/release/packages/driver/pini.ll"
if grep -q -E '@[A-Za-z_]+__(String|Array)\(' "$guard_ir"; then
    echo " 行不通  [构建] 编译器产物含标准库扩展符号；构建须带 --no-stdlib" >&2
    exit 1
fi

# 回读：二进制必须在，更新数按时间戳判，避免把「全部跳过」当成「构建成功」。
python3 - "$root" "$started" <<'PY'
"""回读构建产物：二进制须存在，本次更新数按起始时间戳统计。"""
import datetime
import sys
from pathlib import Path

root = Path(sys.argv[1])
started = int(sys.argv[2])

binary = root / ".build" / "release" / "bin" / "pini"
if not binary.is_file():
    print(f" 行不通  [构建] 缺产物 {binary}", file=sys.stderr)
    raise SystemExit(1)
lsp_binary = root / ".build" / "release" / "bin" / "pini-lsp"
if not lsp_binary.is_file():
    print(f" 行不通  [构建] 缺产物 {lsp_binary}", file=sys.stderr)
    raise SystemExit(1)

packages = root / ".build" / "release" / "packages"
lls = sorted(packages.glob("*/*.ll")) if packages.is_dir() else []
fresh = [path for path in lls if path.stat().st_mtime >= started]
total = sum(path.stat().st_size for path in lls)
stamp = datetime.datetime.fromtimestamp(binary.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")

print(f"产物 {binary.relative_to(root)}：{binary.stat().st_size} 字节，最后写入 {stamp}")
print(f"中间产物：{len(lls)} 份 .ll，共 {total / 1024 / 1024:.2f} MB，本次更新 {len(fresh)} 份")
if not fresh:
    print(" 提示  [构建] 本次未更新任何中间产物；刚改过源码时先查是否被增量跳过")
PY
read_rc=$?

# 源码摘要：merge 检出会刷新 .pini 时间戳而内容不变，摘要一致时下游不再判落后。
python3 - "$root" <<'PY'
"""记下本次构建所依据的源码摘要，供对照判据判断产物是否仍有效。"""
import hashlib
import sys
from pathlib import Path

root = Path(sys.argv[1])
files = sorted(path for base in (root / "packages", root / "lsp")
               for path in base.rglob("*.pini") if "src" in path.parts)
digest = hashlib.sha256()
for path in files:
    digest.update(path.relative_to(root).as_posix().encode())
    digest.update(b"\0")
    digest.update(path.read_bytes())
    digest.update(b"\0")
stamp = root / ".build" / "release" / "sources.sha256"
stamp.parent.mkdir(parents=True, exist_ok=True)
stamp.write_text(digest.hexdigest() + "\n", encoding="utf-8")
print(f"源码摘要 {digest.hexdigest()[:16]} 记于 {stamp.relative_to(root)}")
PY

exit "$read_rc"
