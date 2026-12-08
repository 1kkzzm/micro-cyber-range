import ast
import base64
import gzip
import re

import pytest
from pydantic import ValidationError

from orchestrator.topology.schema import FlagArtifact

FLAG = "CR{advanced_challenge_test}"


def _extended_gcd(a: int, b: int) -> tuple[int, int, int]:
    if b == 0:
        return a, 1, 0
    gcd, x, y = _extended_gcd(b, a % b)
    return gcd, y, x - (a // b) * y


def test_rsa_common_modulus_artifact_is_solvable():
    text = FlagArtifact(filename="rsa.txt", generator="rsa-common-modulus").render(FLAG).decode()
    n = int(re.search(r"n  = (\d+)", text).group(1))
    e1 = int(re.search(r"e1 = (\d+)", text).group(1))
    e2 = int(re.search(r"e2 = (\d+)", text).group(1))
    c1 = int(re.search(r"c1 = (\d+)", text).group(1))
    c2 = int(re.search(r"c2 = (\d+)", text).group(1))
    _, a, b = _extended_gcd(e1, e2)
    m1 = pow(c1, a, n) if a >= 0 else pow(pow(c1, -1, n), -a, n)
    m2 = pow(c2, b, n) if b >= 0 else pow(pow(c2, -1, n), -b, n)
    plain = (m1 * m2) % n
    assert plain.to_bytes((plain.bit_length() + 7) // 8, "big").decode() == FLAG


def test_stream_nonce_reuse_artifact_is_solvable():
    text = FlagArtifact(filename="stream.txt", generator="stream-nonce-reuse").render(FLAG).decode()
    c1 = bytes.fromhex(re.search(r"c1_hex = ([0-9a-f]+)", text).group(1))
    c2 = bytes.fromhex(re.search(r"c2_hex = ([0-9a-f]+)", text).group(1))
    known = ast.literal_eval(re.search(r"known_plaintext = (.*)", text).group(1)).encode()
    secret = bytes(x ^ y ^ z for x, y, z in zip(c1, c2, known, strict=False))
    assert FLAG.encode() in secret


def test_license_vm_artifact_accepts_only_the_flag():
    source = FlagArtifact(filename="license.py", generator="license-vm").render(FLAG).decode()
    namespace: dict = {}
    exec(compile(source, "license.py", "exec"), namespace)  # noqa: S102 - testing generated artifact
    assert namespace["check"](FLAG)
    assert not namespace["check"]("CR{wrong}")


def test_nginx_forensics_artifact_contains_base64_flag():
    payload = FlagArtifact(filename="access.log.gz", generator="nginx-forensics").render(FLAG)
    text = gzip.decompress(payload).decode()
    assert base64.urlsafe_b64encode(FLAG.encode()).decode() in text
    assert FLAG not in text


def test_artifact_rejects_content_and_generator_together():
    with pytest.raises(ValidationError):
        FlagArtifact(filename="x.txt", content="{flag}", generator="rsa-common-modulus")
    assert FlagArtifact(filename="x.txt").render(FLAG) == FLAG.encode()
