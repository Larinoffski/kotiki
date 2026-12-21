"""Query the local Prometheus API from the Kotiki application container."""

import argparse
import json
from time import time

import httpx

PROMETHEUS_URL = "http://prometheus:9090/api/v1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="PromQL expression")
    parser.add_argument("--minutes", type=int, help="range ending now, in minutes")
    args = parser.parse_args()

    params = {"query": args.query}
    endpoint = "query"
    if args.minutes is not None:
        if args.minutes < 1:
            parser.error("--minutes must be positive")
        end = int(time())
        params.update(start=str(end - args.minutes * 60), end=str(end), step="5")
        endpoint = "query_range"

    try:
        response = httpx.get(
            f"{PROMETHEUS_URL}/{endpoint}", params=params, timeout=5, trust_env=False
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise SystemExit(f"Prometheus query failed: {error}") from None
    print(json.dumps(response.json()["data"]["result"], indent=2))


if __name__ == "__main__":
    main()
