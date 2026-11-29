#!/usr/bin/env python3
"""Sinh traffic hợp lệ nền: python3 traffic_gen.py --profile http --target http://10.10.1.10/ --rate 2/s

Chạy foreground hoặc dùng --action start/stop --name để quản lý từng profile trong node.
"""

import argparse
import errno
import ipaddress
import math
import random
import re
import select
import socket
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlsplit

PATHS = ["/", "/products?id=1", "/products?id=2", "/products?id=3", "/about"]


def parse_rate(rate: str) -> float:
    try:
        n, unit = rate.split("/")
        interval = {"s": 1, "m": 60}[unit] / float(n)
        if not math.isfinite(interval) or interval <= 0:
            raise ValueError
        return interval
    except (KeyError, ValueError, ZeroDivisionError) as exc:
        raise argparse.ArgumentTypeError(
            "rate cần là số dương hữu hạn, ví dụ 2/s hoặc 6/m"
        ) from exc


class LocalRedirectPolicy(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP_CLIENT = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalRedirectPolicy())


def do_http(target: str) -> None:
    url = target.rstrip("/") + random.choice(PATHS)  # noqa: S311
    try:
        with HTTP_CLIENT.open(url, timeout=3) as r:  # noqa: S310
            print(f"HTTP {r.status} {url}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"HTTP ERR {url}: {exc}", flush=True)


def do_icmp(target: str) -> None:
    subprocess.run(["ping", "-c", "1", "-W", "1", target], check=False)  # noqa: S603,S607


def do_dns(target: str) -> None:
    server = target
    name = random.choice(("intranet.lab.", "mail.lab.", "www.lab."))  # noqa: S311
    result = subprocess.run(
        ["dig", "+time=2", "+tries=1", "+noall", "+comments", "+answer", f"@{server}", name, "A"],
        capture_output=True,
        text=True,
        check=False,
    )
    print(
        f"DNS {name} @{server} exit={result.returncode} {result.stdout.strip() or result.stderr.strip()}",
        flush=True,
    )


def do_ssh(target: str) -> None:
    """Kiểm tra dịch vụ SSH nội bộ qua identification string của server."""
    try:
        with socket.create_connection((target, 22), timeout=2) as sock:
            with sock.makefile("rb") as stream:
                banner = stream.readline(255)
        print(f"SSH {target}: {'ready' if banner.startswith(b'SSH-') else 'unknown'}", flush=True)
    except OSError as exc:
        print(f"SSH {target}: {exc}", flush=True)


PROFILES = {"http": do_http, "icmp": do_icmp, "dns": do_dns, "ssh": do_ssh}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--action", choices=["run", "start", "stop"], default="run")
    ap.add_argument("--name")
    ap.add_argument("--control-fd", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--profile", choices=[*PROFILES, "mixed"])
    ap.add_argument("--target")
    ap.add_argument("--rate", type=parse_rate, default="1/s")
    args = ap.parse_args()
    if args.action in {"start", "stop"}:
        if not args.name or not re.fullmatch(r"[a-zA-Z0-9_-]{1,63}", args.name):
            ap.error("start/stop cần tên profile hợp lệ")
        address = "\0cyberrange.traffic." + args.name
    if args.action == "stop":
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(10)
            try:
                client.connect(address)
            except ConnectionRefusedError:
                return
            client.shutdown(socket.SHUT_WR)
            client.recv(1)
        return
    if args.profile is None or not args.target:
        ap.error("run/start cần --profile và --target")
    interval = args.rate
    if args.profile == "dns":
        try:
            ipaddress.ip_address(args.target)
        except ValueError:
            ap.error("DNS target cần là địa chỉ IP của DNS server trong sandbox")
    targets = {args.profile: args.target}
    if args.profile == "mixed":
        target = args.target
        try:
            address = ipaddress.ip_address(target)
        except ValueError:
            pass
        else:
            if address.version == 6:
                target = f"[{address}]"
        url = target if "://" in target else f"http://{target}"
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            port = parsed.port
        except ValueError as exc:
            ap.error(str(exc))
        if (
            parsed.scheme not in {"http", "https"}
            or not host
            or host.startswith("-")
            or parsed.username is not None
            or port == 0
            or parsed.query
            or parsed.fragment
        ):
            ap.error("mixed target cần hostname, IP hoặc URL gốc HTTP(S) trong lab")
        targets = {"http": url, "dns": host, "icmp": host}
    if args.action == "start":
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            try:
                listener.bind(address)
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    return
                raise
            listener.listen()
            subprocess.Popen(
                [
                    sys.executable,
                    __file__,
                    "--profile",
                    args.profile,
                    "--target",
                    args.target,
                    "--rate",
                    f"{1 / interval}/s",
                    "--control-fd",
                    str(listener.fileno()),
                ],
                pass_fds=(listener.fileno(),),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return
    control = socket.socket(fileno=args.control_fd) if args.control_fd is not None else None
    while True:
        profile = random.choice(list(targets)) if args.profile == "mixed" else args.profile  # noqa: S311
        PROFILES[profile](targets[profile])
        delay = interval * random.uniform(0.7, 1.3)  # noqa: S311
        if control is None:
            time.sleep(delay)
        elif select.select([control], [], [], delay)[0]:
            client, _ = control.accept()
            control.close()
            client.close()
            return


if __name__ == "__main__":
    main()
