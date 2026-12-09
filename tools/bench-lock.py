#!/usr/bin/env python3
"""分族锁的旁路计时：同一批工作跑并行版与串行版，比执行段的墙钟与 CPU 时间。

时间是量，进不了逐字节比对，故读数只在本脚本里出现，判据仍只看两通道输出同不同。
只走解释通道 —— 分族锁在自举解释器里，发射通道的产物不经过它。
注意 `pini test` 每次都要重新编译整个包；那一段与并发无关，先量一次空筛选作基线再扣掉。
"""

import resource
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROBE = ROOT / "packages" / "backend-eval" / "tests" / "bench_probe.pini"
BENCH = ROOT / "tools" / "bench"
TARGET = "backend_eval"
ITERATION_PATTERN = r"次 = \d+"
REPEATS = 1


def cpu_seconds():
    """子进程累计 CPU 秒：与墙钟一比即知有没有多线程真在跑。"""
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def run(args):
    """跑一条 test.sh，答（墙钟秒, CPU 秒, 返回码, 标准输出, 标准错误）；返回码由调用方判。"""
    cpu_before = cpu_seconds()
    started = time.monotonic()
    result = subprocess.run(
        ["bash", str(ROOT / "tools" / "test.sh"), ".", "--target", TARGET,
         "--backend=eval", *args],
        cwd=ROOT, capture_output=True, text=True,
    )
    wall = time.monotonic() - started
    return wall, cpu_seconds() - cpu_before, result.returncode, result.stdout, result.stderr


def measure_baseline(source, test_name):
    """量基线：把同一份语料的迭代数降到一，得「编译 + 发射 + 近零执行」的墙钟与 CPU。

    不用空筛选：那条路径省掉了发射选中的用例，会让执行段虚高约二十秒。
    """
    text = source.read_text(encoding="utf-8")
    lowered, count = re.subn(ITERATION_PATTERN, "次 = 1", text)
    if count == 0:
        print(" 行不通  [旁路计时] 语料里找不到迭代数，基线无从造", file=sys.stderr)
        raise SystemExit(1)
    PROBE.write_text(lowered, encoding="utf-8")
    wall, cpu, code, out, err = run(["--filter", test_name])
    if code != 0:
        print(f" 行不通  [旁路计时] 基线用例未通过：{test_name}", file=sys.stderr)
        print((out + err)[-400:], file=sys.stderr)
        raise SystemExit(1)
    return wall, cpu


def run_case(source, test_name):
    """贴一份语料跑一遍筛过的用例，答（墙钟秒, CPU 秒）；用例不通过即中止。"""
    PROBE.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    best = None
    for _ in range(REPEATS):
        wall, cpu, code, out, err = run(["--filter", test_name])
        if code != 0:
            print(f" 行不通  [旁路计时] 用例未通过：{test_name}", file=sys.stderr)
            print((out + err)[-400:], file=sys.stderr)
            raise SystemExit(1)
        if best is None or wall < best[0]:
            best = (wall, cpu)
    return best


def main():
    global REPEATS
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        REPEATS = int(sys.argv[1])
    PROBE.unlink(missing_ok=True)
    try:
        base_wall, base_cpu = measure_baseline(BENCH / "lock-parallel.pini", "并行走批")
        para_wall, para_cpu = run_case(BENCH / "lock-parallel.pini", "并行走批")
        serial_wall, serial_cpu = run_case(BENCH / "lock-serial.pini", "串行走批")
    finally:
        PROBE.unlink(missing_ok=True)

    print(f"基线 墙钟 {base_wall:.1f}s · CPU {base_cpu:.1f}s（同一份语料迭代数降到一，扣掉编译与发射）")
    para_exec = para_wall - base_wall
    serial_exec = serial_wall - base_wall
    para_exec_cpu = para_cpu - base_cpu
    serial_exec_cpu = serial_cpu - base_cpu
    if para_exec <= 0 or serial_exec <= 0 or para_exec_cpu <= 0 or serial_exec_cpu <= 0:
        print(" 行不通  [旁路计时] 执行段扣成非正数，基线不可信", file=sys.stderr)
        return 1
    print(f"并行版 总 {para_wall:.1f}s · 执行段 {para_exec:.1f}s"
          f" · 执行段 CPU {para_exec_cpu:.1f}s · CPU/墙钟 {para_exec_cpu / para_exec:.2f}")
    print(f"串行版 总 {serial_wall:.1f}s · 执行段 {serial_exec:.1f}s"
          f" · 执行段 CPU {serial_exec_cpu:.1f}s · CPU/墙钟 {serial_exec_cpu / serial_exec:.2f}")
    # 执行段 CPU/墙钟：接近 = 并行跑满，接近一 = 串行。
    ratio = para_exec / serial_exec
    verdict = "有收益" if ratio < 0.85 else "未见收益"
    print(f"执行段 并行/串行 = {ratio:.2f}（总墙钟比值含编译段，不作判据） —— {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
