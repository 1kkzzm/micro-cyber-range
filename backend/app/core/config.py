"""Cấu hình tập trung, đọc từ biến môi trường prefix CR_ (xem .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_weak_secret(value: str, *, min_len: int) -> bool:
    return len(value) < min_len or value.startswith(("dev-only-", "change-me"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CR_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    project_name: str = "Micro Cyber Range"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- persistence ---------------------------------------------------- #
    database_url: str = "postgresql+psycopg://cyberrange:cyberrange@localhost:5432/cyberrange"
    redis_url: str = "redis://localhost:6379/0"

    # --- auth ------------------------------------------------------------ #
    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    ws_ticket_seconds: int = 30
    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str | None = None  # None = không tự tạo admin
    trust_cloudflare_headers: bool = False
    auth_rate_limit_ip: int = Field(default=60, ge=1)
    auth_rate_limit_account: int = Field(default=10, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1)

    # --- scoring --------------------------------------------------------- #
    flag_secret: str = "dev-only-flag-secret"
    flag_prefix: str = "CR"
    check_interval_seconds: int = Field(default=10, ge=1)
    ctf_tcp_port: int = Field(default=0, ge=0, le=65535)
    ctf_tcp_public_host: str = Field(default="127.0.0.1", pattern=r"^[a-zA-Z0-9.:-]+$")
    ctf_tcp_public_port: int = Field(default=9100, ge=1, le=65535)
    campaign_enabled: bool = False  # D15: Beat tu chay campaign; mac dinh TAT
    campaign_interval_seconds: int = 3600

    # --- sandboxes / orchestrator ---------------------------------------- #
    topologies_dir: Path = Path("/srv/topologies")
    readiness_requires_docker: bool = True
    network_driver: Literal["linux-bridge", "docker"] = "linux-bridge"
    vm_enabled: bool = False
    # D16: image cyberrange/attacker-msf (~3.6 GB) chạy module Metasploit thật.
    # Bật CR_MSF_ENABLED=1 mới publish/seed được scenario dùng image này.
    msf_enabled: bool = False
    # `name:` trong docker-compose.yml — trang System cộng RAM các container mang nhãn project này
    compose_project: str = "cyberrange"
    platform_docker_host: str = ""
    max_active_sandboxes_per_user: int = 1
    max_active_sandboxes_total: int = 4  # 16GB RAM host -> giữ an toàn
    sandbox_ttl_minutes: int = 180
    vpn_public_host: str = ""
    vpn_peer_secret: SecretStr = SecretStr("")

    # --- web ------------------------------------------------------------- #
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]
    expose_docs: bool | None = None

    @field_validator("expose_docs", mode="before")
    @classmethod
    def _empty_expose_docs_is_none(cls, value: object) -> object:
        return None if value == "" else value

    # --- managed desktop ------------------------------------------------ #
    desktop_vnc_secret: SecretStr = SecretStr("")
    guacd_host: str = "guacd"

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> Settings:
        if self.env != "prod":
            return self
        if _is_weak_secret(self.jwt_secret, min_len=32):
            raise ValueError(
                "CR_JWT_SECRET must be at least 32 chars and not a placeholder in prod"
            )
        if _is_weak_secret(self.flag_secret, min_len=16):
            raise ValueError(
                "CR_FLAG_SECRET must be at least 16 chars and not a placeholder in prod"
            )
        desktop_secret = self.desktop_vnc_secret.get_secret_value()
        if desktop_secret and _is_weak_secret(desktop_secret, min_len=32):
            raise ValueError(
                "CR_DESKTOP_VNC_SECRET must be >= 32 chars and not a placeholder in prod"
            )
        vpn_secret = self.vpn_peer_secret.get_secret_value()
        if bool(self.vpn_public_host) != bool(vpn_secret):
            raise ValueError(
                "CR_VPN_PUBLIC_HOST and CR_VPN_PEER_SECRET must be configured together in prod"
            )
        if vpn_secret and _is_weak_secret(vpn_secret, min_len=32):
            raise ValueError("CR_VPN_PEER_SECRET must be >= 32 chars and not a placeholder in prod")
        return self

    @property
    def docs_exposed(self) -> bool:
        return self.expose_docs if self.expose_docs is not None else self.env != "prod"

    @property
    def desktop_enabled(self) -> bool:
        return len(self.desktop_vnc_secret.get_secret_value()) >= 32

    @property
    def vpn_enabled(self) -> bool:
        return bool(self.vpn_public_host) and len(self.vpn_peer_secret.get_secret_value()) >= 32

    @property
    def is_test(self) -> bool:
        return self.env == "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
