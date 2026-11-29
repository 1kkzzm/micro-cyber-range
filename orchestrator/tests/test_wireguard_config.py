import base64
import os
import stat

import pytest
from typer.testing import CliRunner

from orchestrator.cli import app
from orchestrator.wireguard import render_client_config

CLIENT_KEY = base64.b64encode(bytes(range(1, 33))).decode()
SERVER_KEY = base64.b64encode(bytes(range(33, 65))).decode()


@pytest.fixture
def profile():
    return {
        "client_private_key": CLIENT_KEY,
        "server_public_key": SERVER_KEY,
        "peer_ipv4": "198.51.100.2",
        "lab_subnet": "192.0.2.0/24",
        "endpoint_host": "vpn.example.test",
        "endpoint_port": 51820,
    }


def test_profile_matches_wg_quick_split_tunnel(profile):
    assert render_client_config(**profile) == (
        "[Interface]\n"
        f"PrivateKey = {CLIENT_KEY}\n"
        "Address = 198.51.100.2/32\n"
        "\n[Peer]\n"
        f"PublicKey = {SERVER_KEY}\n"
        "Endpoint = vpn.example.test:51820\n"
        "AllowedIPs = 192.0.2.0/24\n"
        "PersistentKeepalive = 25\n"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("client_private_key", CLIENT_KEY + "\n"),
        ("client_private_key", base64.b64encode(bytes(32)).decode()),
        ("server_public_key", "A" * 44),
        ("peer_ipv4", "10.3.4.5/32"),
        ("peer_ipv4", "127.0.0.2"),
        ("peer_ipv4", "192.0.2.7"),
        ("lab_subnet", "192.0.2.1/24"),
        ("lab_subnet", "0.0.0.0/0"),
        ("lab_subnet", "192.0.2.0/24,198.51.100.0/24"),
        ("lab_subnet", "2001:db8::/32"),
        ("endpoint_host", "vpn.example.test\nPostUp = fixture"),
        ("endpoint_host", "vpn..example.test"),
        ("endpoint_host", "256.0.0.1"),
        ("endpoint_host", "192.0.2.99"),
        ("endpoint_port", 0),
        ("endpoint_port", 65536),
        ("endpoint_port", True),
    ],
)
def test_rejects_invalid_profile_without_echoing_input(profile, field, value):
    profile[field] = value
    with pytest.raises(ValueError) as error:
        render_client_config(**profile)
    assert CLIENT_KEY not in str(error.value)
    assert SERVER_KEY not in str(error.value)


@pytest.fixture
def cli_config(tmp_path):
    output = tmp_path / "sandbox.conf"
    private = tmp_path / "client.key"
    public = tmp_path / "server.pub"
    private.write_text(CLIENT_KEY + "\n", encoding="ascii")
    public.write_text(SERVER_KEY + "\n", encoding="ascii")
    return output, [
        "vpn-config",
        str(output),
        "--private-key-file",
        str(private),
        "--server-key-file",
        str(public),
        "--peer-ipv4",
        "198.51.100.2",
        "--lab-subnet",
        "192.0.2.0/24",
        "--endpoint-host",
        "198.18.0.1",
        "--endpoint-port",
        "51820",
    ]


def test_cli_writes_private_profile_without_overwriting(cli_config):
    output, args = cli_config
    runner = CliRunner()
    created = runner.invoke(app, args)
    assert created.exit_code == 0, created.output
    assert not created.output
    text = output.read_text(encoding="ascii")
    assert "Endpoint = 198.18.0.1:51820\n" in text
    assert f"PrivateKey = {CLIENT_KEY}\n" in text
    if os.name == "posix":
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
    output.write_text("keep existing profile", encoding="ascii")
    duplicate = runner.invoke(app, args)
    assert duplicate.exit_code == 1
    assert "đã tồn tại" in duplicate.output
    assert output.read_text(encoding="ascii") == "keep existing profile"


def test_cli_validation_failure_creates_no_file(cli_config):
    output, args = cli_config
    args[-1] = "0"
    invalid = CliRunner().invoke(app, args)
    assert invalid.exit_code == 1
    assert "Cổng UDP" in invalid.output
    assert not output.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink semantics")
def test_cli_does_not_follow_an_existing_output_symlink(cli_config):
    output, args = cli_config
    target = output.with_name("unrelated")
    output.symlink_to(target)
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1
    assert output.is_symlink()
    assert not target.exists()
