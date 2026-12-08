"""Cấu hình tập trung, đọc từ biến môi trường prefix CR_ (xem .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # --- scoring --------------------------------------------------------- #
    flag_secret: str = "dev-only-flag-secret"
    flag_prefix: str = "CR"
    check_interval_seconds: int = Field(default=10, ge=1)
    campaign_enabled: bool = False  # D15: Beat tu chay campaign; mac dinh TAT
    campaign_interval_seconds: int = 3600

    # --- sandboxes / orchestrator ---------------------------------------- #
    topologies_dir: Path = Path("/srv/topologies")
    readiness_requires_docker: bool = True
    network_driver: Literal["linux-bridge", "docker"] = "linux-bridge"
    vm_enabled: bool = False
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

    # --- managed desktop ------------------------------------------------ #
    desktop_vnc_secret: SecretStr = SecretStr("")
    guacd_host: str = "guacd"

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
