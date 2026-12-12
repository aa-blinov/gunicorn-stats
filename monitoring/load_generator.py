from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Tuple

import requests


def run_worker(urls: List[str], iterations: int, timeout: float = 30.0) -> Tuple[int, int]:
    """Returns (succeeded, failed). The default timeout outlives the queue an
    8-thread run builds against 4 one-thread workers."""
    succeeded = 0
    failed = 0
    with requests.Session() as session:
        for _ in range(iterations):
            url = random.choice(urls)
            try:
                response = session.get(url, timeout=timeout)
                response.raise_for_status()
                succeeded += 1
            except requests.RequestException as exc:
                failed += 1
                print(f"Request to {url} failed: {exc}")
            time.sleep(random.uniform(0.05, 0.25))
    return succeeded, failed


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate demo load for the Gunicorn sample app")
    parser.add_argument("--host", default="http://127.0.0.1:8000", help="Base URL of the Flask app")
    parser.add_argument("--threads", type=int, default=6, help="Concurrent client threads")
    parser.add_argument("--iterations", type=int, default=30, help="Requests per client thread")
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Per-request timeout in seconds (default 30; the demo queue needs more than 10)",
    )
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be >= 1")
    if args.iterations < 0:
        parser.error("--iterations must be >= 0")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")
    return args


def main(argv: List[str] | None = None) -> None:
    args = parse_args(argv)

    urls = [
        f"{args.host}/work/io?delay={delay}&jitter=0.4" for delay in (0.5, 1.5, 2.0)
    ] + [
        f"{args.host}/work/cpu?cycles={cycles}" for cycles in (200_000, 400_000)
    ] + [
        f"{args.host}/work/mixed?delay=0.4&cycles=300000"
    ]

    print(
        "Starting load generation with",
        args.threads,
        "threads x",
        args.iterations,
        "requests against",
        len(urls),
        "routes",
    )
    total_ok = 0
    total_failed = 0
    with ThreadPoolExecutor(max_workers=args.threads) as executor:
        futures = [
            executor.submit(run_worker, urls, args.iterations, args.timeout)
            for _ in range(args.threads)
        ]
        for future in as_completed(futures):
            ok, failed = future.result()
            total_ok += ok
            total_failed += failed

    print(f"Load generation finished: {total_ok} succeeded, {total_failed} failed.")


if __name__ == "__main__":
    main()
