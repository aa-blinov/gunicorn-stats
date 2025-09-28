from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List

import requests


def run_worker(urls: List[str], iterations: int) -> None:
    for _ in range(iterations):
        url = random.choice(urls)
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            print(f"Request to {url} failed: {exc}")
        time.sleep(random.uniform(0.05, 0.25))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate demo load for the Gunicorn sample app")
    parser.add_argument("--host", default="http://127.0.0.1:8000", help="Base URL of the Flask app")
    parser.add_argument("--threads", type=int, default=6, help="Concurrent client threads")
    parser.add_argument("--iterations", type=int, default=30, help="Requests per client thread")
    args = parser.parse_args()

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
    with ThreadPoolExecutor(max_workers=args.threads) as executor:
        futures = [executor.submit(run_worker, urls, args.iterations) for _ in range(args.threads)]
        for future in as_completed(futures):
            future.result()

    print("Load generation finished.")


if __name__ == "__main__":
    main()
