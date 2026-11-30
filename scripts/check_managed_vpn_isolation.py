"""Verify isolation of two managed VPN fixtures on the Ubuntu server."""

from __future__ import annotations

import argparse
import base64
import configparser
import json
import secrets
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from pathlib import Path

LAB = IPv4Network("10.23.93.0/24")
TARGET = "http://10.23.93.10:8089/"


def run(*args, expected=0):
    result = subprocess.run(args, text=True, capture_output=True, timeout=15)  # noqa: S603
    if result.returncode != expected:
        raise RuntimeError(f"{args[0]} returned {result.returncode}; expected {expected}")
    return result.stdout.strip()


def profile(path, local_addresses):
    config = configparser.ConfigParser(interpolation=None)
    try:
        config.read_string(path.read_text())
    except configparser.Error:
        raise ValueError("Malformed WireGuard profile") from None
    if (
        config.defaults()
        or set(config.sections()) != {"Interface", "Peer"}
        or set(config["Interface"]) != {"address", "privatekey"}
        or set(config["Peer"]) != {"allowedips", "endpoint", "persistentkeepalive", "publickey"}
    ):
        raise ValueError("Expected a managed WireGuard configuration without hooks")
    endpoint, _, port = config["Peer"]["endpoint"].rpartition(":")
    if (
        IPv4Address(endpoint) not in local_addresses
        or not 1 <= int(port) <= 65535
        or IPv4Network(config["Peer"]["allowedips"]) != LAB
        or IPv4Interface(config["Interface"]["address"]) != IPv4Interface("10.99.0.2/32")
        or config["Peer"]["persistentkeepalive"] != "25"
    ):
        raise ValueError("Configuration does not match the local managed VPN fixture")
    for key in (config["Interface"]["privatekey"], config["Peer"]["publickey"]):
        if len(base64.b64decode(key, validate=True)) != 32:
            raise ValueError("Invalid WireGuard key length")
    return config, endpoint


@contextmanager
def client(folder, config, endpoint, network, suffix):
    name = folder.name[-8:] + suffix
    namespace = "mcr-" + name
    uplink = "mw" + name
    gateway, address = network.hosts()
    cfg = folder / f"wg-{suffix}.conf"
    with cfg.open("w", encoding="ascii") as stream:
        config.write(stream)
    cfg.chmod(0o600)

    def inside(*args, expected=0):
        return run("ip", "netns", "exec", namespace, *args, expected=expected)

    run("ip", "netns", "add", namespace)
    try:
        run(
            "ip",
            "link",
            "add",
            uplink,
            "type",
            "veth",
            "peer",
            "name",
            "uplink",
            "netns",
            namespace,
        )
        run("ip", "addr", "add", f"{gateway}/30", "dev", uplink)
        run("ip", "link", "set", uplink, "up")
        inside("ip", "link", "set", "lo", "up")
        inside("ip", "addr", "add", f"{address}/30", "dev", "uplink")
        inside("ip", "link", "set", "uplink", "up")
        inside("ip", "route", "add", f"{endpoint}/32", "via", str(gateway))
        inside("wg-quick", "up", str(cfg))
        yield inside, str(gateway), f"wg-{suffix}"
    finally:
        run("ip", "netns", "del", namespace)


class ManagementProbe(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"management-fixture")

    def log_message(self, *_):
        pass


def check_management(client_a, gateway, device, peer):
    with HTTPServer((gateway, 0), ManagementProbe) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            port = server.server_port
            connection = HTTPConnection(gateway, port, timeout=2)
            try:
                connection.request("GET", "/")
                assert connection.getresponse().read() == b"management-fixture"
            finally:
                connection.close()
            target = f"{gateway}/32"
            client_a("wg", "set", device, "peer", peer, "allowed-ips", f"{LAB},{target}")
            client_a("ip", "route", "add", target, "dev", device)
            route = json.loads(client_a("ip", "-j", "route", "get", gateway))
            assert route[0]["dev"] == device
            client_a(
                "curl",
                "--noproxy",
                "*",
                "-fsS",
                "--max-time",
                "2",
                f"http://{gateway}:{port}/",
                expected=28,
            )
        finally:
            server.shutdown()
            thread.join()


def check(profile_a, profile_b):
    local_addresses = {
        IPv4Address(info["local"])
        for link in json.loads(run("ip", "-4", "-j", "addr", "show"))
        for info in link["addr_info"]
    }
    a, endpoint = profile(profile_a, local_addresses)
    b, endpoint_b = profile(profile_b, local_addresses)
    if (
        a["Peer"]["endpoint"] == b["Peer"]["endpoint"]
        or a["Interface"]["privatekey"] == b["Interface"]["privatekey"]
    ):
        raise ValueError("Expected two independent VPN endpoints and client keys")

    existing = [
        IPv4Network(entry["dst"], strict=False)
        for entry in json.loads(run("ip", "-4", "-j", "route", "show", "table", "main"))
        if entry["dst"] != "default"
    ]
    base = int(IPv4Address("198.18.0.0")) + 16 * secrets.randbelow(8192)
    test_network = IPv4Network((base, 28))
    if any(net.overlaps(test_network) for net in existing):
        raise RuntimeError("The reserved fixture subnet overlaps a host route")
    net_a, net_b, net_cross, _ = test_network.subnets(new_prefix=30)

    with tempfile.TemporaryDirectory(prefix="mcr-vpn-isolation-") as scratch:
        folder = Path(scratch)
        with (
            client(folder, a, endpoint, net_a, "a") as (left, gateway, device),
            client(folder, b, endpoint_b, net_b, "b") as (right, _, _),
        ):
            curl = ("curl", "--noproxy", "*", "-fsS", "--max-time", "3", TARGET)
            assert left(*curl) == "lab-a" and right(*curl) == "lab-b"
            check_management(left, gateway, device, a["Peer"]["publickey"])
            a["Peer"] = dict(b["Peer"])
            with client(folder, a, endpoint_b, net_cross, "cross") as (cross, _, _):
                cross(*curl, expected=28)
    print("PASS: each VPN reached its overlapping lab, peer A was denied by B, and host scope held")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile_a", type=Path)
    parser.add_argument("profile_b", type=Path)
    args = parser.parse_args()
    check(args.profile_a, args.profile_b)
