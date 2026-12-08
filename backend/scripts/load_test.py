"""Load test: many simultaneous users calling the API, then requests per second and response times.

    uv run python scripts/load_test.py http://localhost:8000 --users 50 --seconds 20
    LOAD_TEST_TOKEN=<a Clerk session token> uv run python scripts/load_test.py https://your.domain --auth

Without --auth it calls the public health endpoints (proxy + API processes + database pool). With --auth it
also lists projects, the busiest signed-in read. Expensive calls (generate, render) are left out on purpose:
they are limited per user (backend/app/services/limits.py), and the worker queue is tested in tests/test_queue.py.
"""

import argparse
import asyncio
import os
import statistics
import time
from collections import Counter

import httpx


async def user(client: httpx.AsyncClient, paths: list[str], until: float, times: list[float], codes: Counter):
    i = 0
    while time.monotonic() < until:
        path = paths[i % len(paths)]
        i += 1
        started = time.perf_counter()
        try:
            r = await client.get(path)
            codes[r.status_code] += 1
        except httpx.HTTPError as exc:
            codes[type(exc).__name__] += 1
            continue
        times.append((time.perf_counter() - started) * 1000)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url")
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--auth", action="store_true", help="also call signed-in endpoints (needs LOAD_TEST_TOKEN)")
    args = ap.parse_args()

    paths = ["/api/v1/health", "/api/v1/health/db"]
    headers = {}
    if args.auth:
        headers["Authorization"] = f"Bearer {os.environ['LOAD_TEST_TOKEN']}"
        paths += ["/api/v1/projects", "/api/v1/me"]
    times: list[float] = []
    codes: Counter = Counter()
    limits = httpx.Limits(max_connections=args.users)
    async with httpx.AsyncClient(base_url=args.base_url, headers=headers, timeout=30, limits=limits) as client:
        until = time.monotonic() + args.seconds
        await asyncio.gather(*(user(client, paths, until, times, codes) for _ in range(args.users)))

    if not times:
        print("No successful requests:", dict(codes))
        return
    q = statistics.quantiles(times, n=100)
    print(f"{len(times)} requests in {args.seconds}s from {args.users} users: {len(times) / args.seconds:.0f} per second")
    print(f"response time ms: p50 {q[49]:.0f}  p95 {q[94]:.0f}  p99 {q[98]:.0f}  max {max(times):.0f}")
    print("status codes:", dict(codes))


if __name__ == "__main__":
    asyncio.run(main())
