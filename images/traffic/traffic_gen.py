#!/usr/bin/env python3
"""Sinh traffic hợp lệ nền: python3 traffic_gen.py --profile http --target http://10.10.1.10/ --rate 2/s

Chạy bởi attacks.start_traffic (docker exec detach). Dừng bằng pkill -f.
"""

import argparse
import random
import subprocess
import time
import urllib.request

PATHS = ["/", "/products?id=1", "/products?id=2", "/products?id=3", "/about"]


def parse_rate(rate: str) -> float:
    n, unit = rate.split("/")
    per = {"s": 1, "m": 60}[unit]
    return per / float(n)  # giây giữa 2 request


def do_http(target: str) -> None:
    url = target.rstrip("/") + random.choice(PATHS)  # noqa: S311
    try:
        with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310
            print(f"HTTP {r.status} {url}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"HTTP ERR {url}: {exc}", flush=True)


def do_icmp(target: str) -> None:
    subprocess.run(["ping", "-c", "1", "-W", "1", target], check=False)  # noqa: S603,S607


def do_dns(target: str) -> None:
    # TODO(SEC): dig @<dns-server> <random name>; target = IP DNS server trong sandbox
    subprocess.run(["dig", "+short", f"@{target}", "intranet.lab"], check=False)  # noqa: S603,S607


PROFILES = {"http": do_http, "icmp": do_icmp, "dns": do_dns}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=[*PROFILES, "mixed"], required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--rate", default="1/s")
    args = ap.parse_args()
    interval = parse_rate(args.rate)
    while True:
        fn = random.choice(list(PROFILES.values())) if args.profile == "mixed" else PROFILES[args.profile]  # noqa: S311
        fn(args.target)
        time.sleep(interval * random.uniform(0.7, 1.3))  # noqa: S311  jitter cho giống người thật


if __name__ == "__main__":
    main()
