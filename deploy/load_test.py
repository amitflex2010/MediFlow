"""A basic load test of the busiest reads: `python deploy/load_test.py https://clinic.example.com`.

Signs in once with LOAD_EMAIL / LOAD_PASSWORD (a clinic admin), then has many clients read at once.
Needs httpx. --insecure accepts a self-signed certificate (local trials only).
"""

import argparse
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--clients", type=int, default=20)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--insecure", action="store_true")
    args = parser.parse_args()
    client = httpx.Client(
        base_url=args.url.rstrip("/") + "/api/v1",
        verify=not args.insecure,
        timeout=30,
        limits=httpx.Limits(max_connections=args.clients),
    )
    login = client.post(
        "/auth/login", json={"email": os.environ["LOAD_EMAIL"], "password": os.environ["LOAD_PASSWORD"]}
    )
    login.raise_for_status()
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    clinic = client.get("/clinics").raise_for_status().json()[0]["id"]
    paths = [
        "/ready",
        "/clinics",
        f"/doctors?clinic_id={clinic}",
        f"/appointments?clinic_id={clinic}",
        f"/front-desk/dashboard?clinic_id={clinic}",
    ]
    end = time.monotonic() + args.seconds

    def one(start_at: int) -> list[tuple[str, float, bool]]:
        done, i = [], start_at
        while time.monotonic() < end:
            path = paths[i % len(paths)]
            began = time.perf_counter()
            try:
                ok = client.get(path).status_code == 200
            except httpx.HTTPError:
                ok = False
            done.append((path.split("?")[0], (time.perf_counter() - began) * 1000, ok))
            i += 1
        return done

    with ThreadPoolExecutor(args.clients) as pool:
        results = [r for batch in pool.map(one, range(args.clients)) for r in batch]
    errors = sum(1 for r in results if not r[2])
    print(f"{args.clients} clients, {args.seconds}s: {len(results)} requests, "
          f"{len(results) / args.seconds:.0f}/s, {errors} failed")
    print(f"{'request':26}{'count':>7}{'median ms':>11}{'95% ms':>9}{'worst ms':>10}")
    for name in sorted({r[0] for r in results}):
        ms = sorted(r[1] for r in results if r[0] == name)
        p95 = ms[int(len(ms) * 0.95) - 1] if len(ms) > 1 else ms[0]
        print(f"{name:26}{len(ms):>7}{statistics.median(ms):>11.0f}{p95:>9.0f}{ms[-1]:>10.0f}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
