#!/usr/bin/env bash
# tools/strict-gaps.sh — 严格标注判据的手动入口：缺口归零才算通过，读数行是唯一判据。
# 不进合并流水线：缺口随语料增减而波动，逐次红绿会把注意力从别的门禁上挪走。
#  注意  这条腿只认自举产物：`--strict-types` 是自举驱动的开关，宿主 CLI 没有它。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
cd "$root" || exit 1

pini="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini}"
if [ ! -x "$pini" ]; then
    echo " 行不通  [严格标注] 缺 $pini；先 bash tools/build.sh" >&2
    exit 1
fi

out="$("$pini" check . --strict-types 2>&1)"
code=$?
printf '%s\n' "$out"
if [ "$code" -ne 0 ] || ! printf '%s\n' "$out" | grep -q '^strict-gaps 0$'; then
    echo " 行不通  [严格标注] 缺口不为零：补标注用 pini fmt --fill-types -w" >&2
    exit 1
fi
echo " 完成  [严格标注] 缺口为零"
