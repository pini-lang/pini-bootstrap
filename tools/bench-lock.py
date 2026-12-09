#!/usr/bin/env python3
"""分族锁的旁路计时：同一批工作跑并行版与串行版，比墙钟与 CPU 时间。

时间是量，进不了逐字节比对，故读数只在本脚本里出现，判据仍只看两通道输出同不同。
只走解释通道 —— 分族锁在自举解释器里，发射通道的产物不经过它。
"""

import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROBE = ROOT / "packages" / "backend-eval" / "tests" / "bench_probe.pini"
BENCH = ROOT / "tools" / "bench"
TARGET = "backend_eval"


def cpu_seconds():
    """子进程累计 CPU 秒：与墙钟一比即知有没有多线程真在跑。"""
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def run_case(source, test_name):
    """贴一份语料跑一遍筛过的用例，答（墙钟秒, CPU 秒）；用例不通过即中止。"""
    PROBE.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    cpu_before = cpu_seconds()
    started = time.monotonic()
    result = subprocess.run(
        ["bash", str(ROOT / "tools" / "test.sh"), ".", "--target", TARGET,
         "--backend=eval", "--filter", test_name],
        cwd=ROOT, capture_output=True, text=True,
    )
    wall = time.monotonic() - started
    cpu = cpu_seconds() - cpu_before
    if result.returncode != 0:
        print(f" 行不通  [旁路计时] 用例未通过：{test_name}", file=sys.stderr)
        print(result.stdout[-400:], file=sys.stderr)
        raise SystemExit(1)
    return wall, cpu


def main():
    try:
        para_wall, para_cpu = run_case(BENCH / "lock-parallel.pini", "并行走批")
        print(f"并行版 墙钟 {para_wall:.1f}s · CPU {para_cpu:.1f}s")
        serial_wall, serial_cpu = run_case(BENCH / "lock-serial.pini", "串行走批")
        print(f"串行版 墙钟 {serial_wall:.1f}s · CPU {serial_cpu:.1f}s")
    finally:
        PROBE.unlink(missing_ok=True)

    para_load = para_cpu / para_wall if para_wall > 0 else 0
    serial_load = serial_cpu / serial_wall if serial_wall > 0 else 0
    print(f"CPU/墙钟 并行 {para_load:.2f} · 串行 {serial_load:.2f}（前者明显更高即多线程真在跑）")
    if serial_wall <= 0:
        print(" 行不通  [旁路计时] 串行版读数为零", file=sys.stderr)
        return 1
    ratio = para_wall / serial_wall
    verdict = "有收益" if ratio < 0.85 else "未见收益"
    print(f"并行/串行 = {ratio:.2f} —— {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
