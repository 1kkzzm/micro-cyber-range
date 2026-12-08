"""Generate advanced, per-user CTF artifacts without embedding the flag literally.

These are original implementations of classic challenge classes. The public
repositories SniperOJ/Attack-Defense-Challenges and sajjadium/ctf-archives were
used as references for challenge *concepts*; no third-party challenge binary or
service code is copied here.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import random
import secrets

# Fixed 2048-bit modulus generated for this exercise. The common-modulus attack
# does not require factoring it; only a and b with a*e1 + b*e2 = 1.
RSA_N = int(
    "2477934755597165594480778529125519468782721605196788433617496400282473684212424333407330320125269182610"
    "969937822925437535874140926057365988028860484051365518533960610191913496153109765374425981476964172470"
    "234813167646875492047312092229994183034427492650301145147923877320646383824044895078061761900805959038747"
    "675493393067604965639659041969132112309500141989081941527812801076653719376991666666071115683187765147512"
    "094483782792880624104579552708924820713249521561495765513375641364369837892533957616157157669116520793318"
    "5481349506602984552987039293688386204411998477707595879154439006619557588309405884783181784253337"
)
RSA_E1 = 65537
RSA_E2 = 17


def _rsa_common_modulus(flag: str) -> bytes:
    message = int.from_bytes(flag.encode(), "big")
    c1 = pow(message, RSA_E1, RSA_N)
    c2 = pow(message, RSA_E2, RSA_N)
    return (
        "RSA common modulus\n"
        "==================\n\n"
        "The same ASCII message was encrypted twice under one RSA modulus,\n"
        "with two different public exponents.\n\n"
        f"n  = {RSA_N}\n"
        f"e1 = {RSA_E1}\n"
        f"e2 = {RSA_E2}\n"
        f"c1 = {c1}\n"
        f"c2 = {c2}\n\n"
        "Recover the plaintext message and submit it as the flag.\n"
        "Hint: gcd(e1, e2) = 1, so find a and b with a*e1 + b*e2 = 1,\n"
        "then combine c1^a and c2^b modulo n (use modular inverses for\n"
        "negative exponents).\n"
    ).encode()


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    stream = bytearray()
    counter = 0
    while len(stream) < length:
        stream.extend(hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(stream[:length])


def _stream_nonce_reuse(flag: str) -> bytes:
    key = secrets.token_bytes(16)
    nonce = secrets.token_bytes(8)
    known = b"Public message: this ciphertext is intentionally known. "
    secret = f"Secret message: {flag}".encode()
    length = max(len(known), len(secret))
    known = known.ljust(length, b" ")
    secret = secret.ljust(length, b" ")
    stream = _keystream(key, nonce, length)
    c1 = bytes(a ^ b for a, b in zip(known, stream, strict=False))
    c2 = bytes(a ^ b for a, b in zip(secret, stream, strict=False))
    return (
        "Stream cipher nonce reuse\n"
        "=========================\n\n"
        "A custom SHA-256 counter stream cipher reused the same key and nonce\n"
        "for two messages. One plaintext is public:\n\n"
        f"known_plaintext = {known.decode()!r}\n\n"
        f"c1_hex = {c1.hex()}\n"
        f"c2_hex = {c2.hex()}\n\n"
        "XOR c1 with c2, then XOR the result with known_plaintext to recover\n"
        "the second message. Submit the flag contained in that message.\n"
    ).encode()


def _license_vm(flag: str) -> bytes:
    data = flag.encode()

    def forward(value: bytes) -> list[int]:
        result: list[int] = []
        for index, byte in enumerate(value):
            mixed = byte ^ 0xA7
            mixed = ((mixed << 3) | (mixed >> 5)) & 0xFF
            result.append((mixed + index * 13 + 7) & 0xFF)
        return result

    values = forward(data)
    third = (len(values) + 2) // 3
    parts = [values[0:third], values[third : third * 2], values[third * 2 :]]
    script = f'''#!/usr/bin/env python3
"""Offline license checker. Recover the license key accepted by this program."""
import sys

_A = {parts[0]!r}
_B = {parts[1]!r}
_C = {parts[2]!r}


def _load():
    values = []
    for part in (_A, _B, _C):
        values.extend(part)
    return values


def _mix(value):
    result = []
    for index, byte in enumerate(value):
        mixed = byte ^ 0xA7
        mixed = ((mixed << 3) | (mixed >> 5)) & 0xFF
        result.append((mixed + index * 13 + 7) & 0xFF)
    return result


def check(key):
    return _mix(key.encode()) == _load()


if __name__ == "__main__":
    key = sys.argv[1] if len(sys.argv) > 1 else input("license key: ").strip()
    print("License accepted" if check(key) else "Invalid license")
'''
    return script.encode()


def _nginx_log(flag: str) -> bytes:
    rng = random.Random(secrets.randbits(32))  # noqa: S311 - synthetic log noise
    encoded = base64.urlsafe_b64encode(flag.encode()).decode()
    decoys = [
        base64.urlsafe_b64encode(secrets.token_bytes(24)).decode().rstrip("=") for _ in range(3)
    ]
    lines: list[str] = []
    for index in range(240):
        status = rng.choice([200, 200, 200, 301, 404])
        path = rng.choice(
            ["/", "/login", "/assets/app.js", "/api/health", "/admin", "/static/logo.png"]
        )
        ip = f"10.20.{rng.randint(0, 3)}.{rng.randint(2, 250)}"
        user_agent = rng.choice(["Mozilla/5.0", "curl/8.5.0", "python-requests/2.32"])
        cookie = ""
        if index == 137:
            cookie = f' "Cookie: session={encoded}"'
        elif index in (12, 88):
            cookie = f' "Cookie: session={decoys.pop()}"'
        lines.append(
            f"{ip} - - [08/Dec/2026:{index % 24:02d}:{index % 60:02d}:00 +0000] "
            f'"GET {path} HTTP/1.1" {status} {rng.randint(120, 9000)} "-" "{user_agent}"{cookie}'
        )
    return gzip.compress("\n".join(lines).encode(), mtime=0)


_GENERATORS = {
    "rsa-common-modulus": _rsa_common_modulus,
    "stream-nonce-reuse": _stream_nonce_reuse,
    "license-vm": _license_vm,
    "nginx-forensics": _nginx_log,
}


def render_generated(kind: str, flag: str) -> bytes:
    try:
        generator = _GENERATORS[kind]
    except KeyError as exc:  # pragma: no cover - schema validates the name
        raise ValueError(f"Unknown artifact generator: {kind}") from exc
    return generator(flag)
