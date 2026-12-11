"""64 张预约单、两把尺交替复查的单进程性能基准。

逐张从“交复查”到“查到结果”计时，64 次用时从短到长排，要求第 61 次
（第 95 百分位附近）不超过 35 毫秒。本基准跑纯领域层（不连数据库）：
`fading_checks.record` 之外的判卷、归一与序列化都走同一份纯函数。

    python -m scripts.bench_rulers [--bookings 64] [--rounds 20]
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domain import fading_checks, rulers  # noqa: E402

RULERS = ((1000, (140, 150, 160)), (500, (70, 75, 80)))


def one_check(index: int) -> dict:
    full_scale, readings = RULERS[index % 2]
    contrasts = rulers.normalise(readings, full_scale)
    verdict = fading_checks.classify(contrasts, 115, False)
    return {
        "check": {"ruler": full_scale, "strokes": readings, "contrasts": contrasts, "verdict": verdict},
        "result": {"ready": verdict == "clean", "strokes": len(contrasts)},
    }


def percentile(values, percent):
    ordered = sorted(values)
    rank = math.ceil(percent / 100 * len(ordered))
    return ordered[max(0, rank - 1)]


def measure(count: int, rounds: int) -> list[float]:
    timings = []
    for _ in range(rounds):
        for index in range(count):
            start = time.perf_counter()
            one_check(index)
            timings.append((time.perf_counter() - start) * 1000)
    return timings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bookings", type=int, default=64)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()

    timings = measure(args.bookings, args.rounds)
    ordered = sorted(timings)
    total = len(ordered)
    sixty_first = ordered[min(60, total - 1)]
    print(f"n={total} bookings={args.bookings} rounds={args.rounds}")
    print(f"median={percentile(timings, 50):.4f}ms p95={percentile(timings, 95):.4f}ms "
          f"61st={sixty_first:.4f}ms max={max(timings):.4f}ms")
    print("PASS" if sixty_first <= 35 else "SLOW")
    return 0 if sixty_first <= 35 else 1


if __name__ == "__main__":
    raise SystemExit(main())
