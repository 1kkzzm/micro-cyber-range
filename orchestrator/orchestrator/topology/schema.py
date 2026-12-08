"""Pydantic models cho Topology DSL (apiVersion: cyberrange.io/v1).

Đây là "hợp đồng dữ liệu" dùng chung giữa:
  - Instructor (viết YAML)          -> docs/05-topology-dsl.md
  - Orchestrator (dựng sandbox)     -> engine.py
  - Backend (lưu Scenario, sinh challenge, chạy attack)
  - Frontend (vẽ graph)             -> GET /sandboxes/{id}/topology

Quy ước: field YAML dùng camelCase ở metadata, snake_case ở phần còn lại cho
đơn giản (giữ nguyên tên Python). Mọi thay đổi schema phải cập nhật docs + test.
"""

from __future__ import annotations

import base64
import codecs
import gzip
import ipaddress
import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

# Tên node/network: chữ thường, số, gạch ngang; ngắn để ghép vào tên container.
NAME_RE = r"^[a-z][a-z0-9-]{0,19}$"
IFACE_RE = r"^eth([1-9]|1[0-5])$"  # eth0 dành riêng (không dùng), tối đa 15 iface
MEMORY_RE = re.compile(r"^\d+(\.\d+)?[kmg]$", re.IGNORECASE)

MAX_NODES_PER_SANDBOX = 10  # spec 3.3: up to 10 nodes per student sandbox

Name = Annotated[str, Field(pattern=NAME_RE)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class NodeKind(StrEnum):
    ROUTER = "router"  # FRRouting, ip_forward=1
    HOST = "host"  # client/workstation Linux tối giản
    SERVER = "server"  # dịch vụ mục tiêu (web, ssh, dns...)
    ATTACKER = "attacker"  # nmap/hydra/hping3... nơi attack engine exec script
    IDS = "ids"  # Suricata, nhận traffic mirror
    TRAFFIC = "traffic"  # benign traffic generator
    DESKTOP = "desktop"  # node có GUI (VNC) - tùy chọn, truy cập qua Guacamole
    VPN = "vpn"  # managed WireGuard ingress for one sandbox segment
    VM = "vm"  # VM nhẹ: QEMU/KVM chạy trong container (images/vm), guest có kernel riêng


class ConsoleType(StrEnum):
    SHELL = "shell"  # xterm.js <-> WS <-> docker exec
    VNC = "vnc"
    SSH = "ssh"
    RDP = "rdp"
    NONE = "none"


DESKTOP_PORTS = {ConsoleType.VNC: 5900, ConsoleType.SSH: 2222, ConsoleType.RDP: 3389}


# --------------------------------------------------------------------------- #
# Metadata & defaults
# --------------------------------------------------------------------------- #
class Metadata(StrictModel):
    name: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    estimated_minutes: int = Field(default=60, alias="estimatedMinutes", ge=5, le=600)
    tags: list[str] = []


class Resources(StrictModel):
    """Map trực tiếp sang cgroup v2 qua Docker (nano_cpus, mem_limit, pids_limit)."""

    cpus: float = Field(default=0.25, gt=0, le=2.0)
    memory: str = "128m"
    pids: int = Field(default=256, ge=32, le=4096)

    @field_validator("memory")
    @classmethod
    def _memory_fmt(cls, v: str) -> str:
        if len(v) > 16 or not MEMORY_RE.fullmatch(v):
            raise ValueError("memory phải dạng <số><k|m|g>, ví dụ 128m")
        return v.lower()


VM_MAX_MEMORY = 512 * 1024**2  # ngân sách RAM: 1 VM guest <= 512 MB (docs/02 rủi ro A18)


class VmSpec(StrictModel):
    """Cấu hình guest của node `kind: vm` (QEMU). Container được cấp thêm phần overhead của QEMU."""

    memory: str = "256m"  # RAM của guest
    vcpus: int = Field(default=1, ge=1, le=2)

    @field_validator("memory")
    @classmethod
    def _vm_memory(cls, v: str) -> str:
        if len(v) > 16 or not MEMORY_RE.fullmatch(v):
            raise ValueError("vm.memory phải dạng <số><k|m|g>, ví dụ 256m")
        unit = v[-1].lower()
        size = float(v[:-1]) * {"k": 1024, "m": 1024**2, "g": 1024**3}[unit]
        if size > VM_MAX_MEMORY:
            raise ValueError("vm.memory tối đa 512m (ngân sách RAM của sandbox)")
        if size < 64 * 1024**2:
            raise ValueError("vm.memory tối thiểu 64m")
        return v.lower()


class Defaults(StrictModel):
    resources: Resources = Resources()


# --------------------------------------------------------------------------- #
# Networks & nodes
# --------------------------------------------------------------------------- #
class Network(StrictModel):
    """Một L2 segment = một Linux bridge riêng của sandbox.

    Link point-to-point giữa 2 router cũng là một Network có đúng 2 thành viên.
    `subnet` chỉ dùng để validate IP của interface (không cấp DHCP).
    """

    name: Name
    subnet: str | None = None
    description: str = ""

    @field_validator("subnet")
    @classmethod
    def _subnet(cls, v: str | None) -> str | None:
        if v is not None:
            ipaddress.ip_network(v, strict=True)
        return v


class Interface(StrictModel):
    name: Annotated[str, Field(pattern=IFACE_RE)]
    network: Name
    ip: str | None = None  # CIDR, ví dụ 10.0.12.1/30. None = không cấu hình L3.

    @field_validator("ip")
    @classmethod
    def _ip(cls, v: str | None) -> str | None:
        if v is not None:
            ipaddress.ip_interface(v)
        return v


class Route(StrictModel):
    dst: str  # "default" hoặc CIDR
    via: str

    @field_validator("via")
    @classmethod
    def _via(cls, v: str) -> str:
        ipaddress.ip_address(v)
        return v


class FileMount(StrictModel):
    """Copy file từ thư mục scenario vào container (docker put_archive)."""

    src: str  # đường dẫn tương đối so với file topology
    dst: str  # đường dẫn tuyệt đối trong container
    mode: str = "0644"


class Console(StrictModel):
    type: ConsoleType = ConsoleType.SHELL
    shell: str = "/bin/sh"
    user: str | None = None  # user trong container khi exec; None = default của image


class Node(StrictModel):
    name: Name
    kind: NodeKind
    image: str
    resources: Resources | None = None
    interfaces: list[Interface] = []
    routes: list[Route] = []
    files: list[FileMount] = []
    exec: list[str] = Field(default=[], description="Lệnh chạy sau khi network đã sẵn sàng")
    env: dict[str, str] = {}
    console: Console = Console()
    vm: VmSpec | None = None  # chỉ cho kind=vm; None -> VmSpec() mặc định
    student_access: bool = True  # False = node ẩn khỏi student (vd: IDS, checker)


# --------------------------------------------------------------------------- #
# Monitoring / traffic / attacks / challenges
# --------------------------------------------------------------------------- #
class IdsConfig(StrictModel):
    node: Name
    networks: list[Name]  # các segment sẽ được mirror (tc mirred) sang IDS


class Monitoring(StrictModel):
    ids: IdsConfig | None = None


class TrafficProfile(StrictModel):
    name: Name
    source: Name = Field(alias="from")
    profile: Literal["http", "dns", "icmp", "ssh", "mixed"]
    target: str  # IP hoặc hostname bên trong sandbox
    rate: str = "1/s"
    autostart: bool = True


class AttackDef(StrictModel):
    key: Name
    title: str
    source: Name = Field(alias="from")
    script: str  # file trong images/attacker/scripts/
    args: dict[str, str | int] = {}
    mitre: str | None = None  # ví dụ T1046
    timeout_seconds: int = Field(default=120, ge=5, le=1800)


class FlagPayload(StrictModel):
    encoding: Literal["text", "base64", "hex", "rot13", "reverse-rot13", "gzip"] = "text"
    content: str | None = Field(default=None, max_length=16_384)

    @field_validator("content")
    @classmethod
    def require_flag_placeholder(cls, value: str | None) -> str | None:
        if value is not None and value.count("{flag}") != 1:
            raise ValueError("content phải chứa đúng một {flag}")
        return value

    def render(self, flag: str) -> bytes:
        content = (self.content or "{flag}").replace("{flag}", flag)
        data = content.encode()
        match self.encoding:
            case "base64":
                return base64.b64encode(data)
            case "hex":
                return data.hex().encode()
            case "rot13":
                return codecs.encode(content, "rot_13").encode()
            case "reverse-rot13":
                return codecs.encode(content, "rot_13")[::-1].encode()
            case "gzip":
                return gzip.compress(data, mtime=0)
        return data


class FlagInjection(FlagPayload):
    node: Name
    path: str


class FlagArtifact(FlagPayload):
    filename: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}$")
    # Generated artifacts do not contain a {flag} template; the generator
    # derives the file from the per-user flag at download time.
    generator: (
        Literal[
            "rsa-common-modulus",
            "stream-nonce-reuse",
            "license-vm",
            "nginx-forensics",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def require_content_or_generator(self) -> FlagArtifact:
        # Without content the inherited renderer writes the flag itself.
        if self.generator is not None and self.content is not None:
            raise ValueError("flag.file không dùng content khi có generator")
        return self

    def render(self, flag: str) -> bytes:
        if self.generator is not None:
            from .artifacts import render_generated

            return render_generated(self.generator, flag)
        return super().render(flag)


class FlagChallenge(StrictModel):
    inject: FlagInjection | None = None
    file: FlagArtifact | None = None
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    service: Literal["reverse-line"] | None = None

    @model_validator(mode="after")
    def require_one_flag_source(self) -> FlagChallenge:
        if (
            sum(value is not None for value in (self.inject, self.file, self.sha256, self.service))
            != 1
        ):
            raise ValueError("flag cần đúng một nguồn")
        return self


class CheckKind(StrEnum):
    PING = "ping"  # from -> target phải ping được
    PING_BLOCKED = "ping_blocked"  # from -> target KHÔNG được ping
    PORT_OPEN = "port_open"
    PORT_CLOSED = "port_closed"
    COMMAND = "command"  # exec trên node, so exit code / regex
    FILE_CONTAINS = "file_contains"
    ATTACK_BLOCKED = "attack_blocked"  # D15: chay probe tan cong, dat khi bi chan (vd: 403) va output KHONG chua flag
    HTTP_OK = "http_ok"  # GET URL tu node, dat khi 2xx va body khop expect_regex
    HTTP_EXPLOIT = "http_exploit"  # chay payload HTTP tu attacker, dat khi khong ro forbidden_regex


class CheckSpec(StrictModel):
    kind: CheckKind
    source: Name | None = Field(default=None, alias="from")
    node: Name | None = None
    target: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    protocol: Literal["tcp", "udp"] = "tcp"
    command: str | None = None
    path: str | None = Field(default=None, max_length=128)
    query: str | None = Field(default=None, max_length=512)
    expect_regex: str | None = None
    expect_exit_code: int | None = 0
    forbidden_regex: str | None = None  # D15: output chua pattern nay -> check FAIL (vd: CR\\{)

    @model_validator(mode="after")
    def validate_http(self) -> CheckSpec:
        if self.kind not in {CheckKind.HTTP_OK, CheckKind.HTTP_EXPLOIT}:
            return self
        if not (self.source and self.target and self.port and self.path):
            raise ValueError("HTTP check cần from/target/port/path")
        if not self.path.startswith("/") or any(char in self.path for char in " \t\r\n"):
            raise ValueError("HTTP path phải bắt đầu bằng / và không có khoảng trắng")
        if self.kind == CheckKind.HTTP_OK and self.query is not None:
            raise ValueError("http_ok không dùng query")
        if self.kind == CheckKind.HTTP_EXPLOIT and (not self.query or not self.forbidden_regex):
            raise ValueError("http_exploit cần query và forbidden_regex")
        if self.query and any(char in self.query for char in "\r\n"):
            raise ValueError("HTTP query không được chứa xuống dòng")
        return self


class Challenge(StrictModel):
    key: Name
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    points: int = Field(ge=0, le=1000)
    type: Literal["flag", "check"]
    flag: FlagChallenge | None = None
    delivery: Literal["workspace", "file", "prompt", "tcp"] = "workspace"
    check: CheckSpec | None = None
    hidden_checks: list[CheckSpec] = Field(default_factory=list)
    hints: list[str] = []
    category: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None
    ) = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    rating: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def validate_delivery(self) -> Challenge:
        source = {
            "prompt": "sha256",
            "tcp": "service",
        }.get(self.delivery)
        if source and (
            self.type != "flag" or self.flag is None or getattr(self.flag, source) is None
        ):
            raise ValueError(f"delivery '{self.delivery}' cần flag.{source}")
        if self.delivery != "tcp" and self.flag and self.flag.service:
            raise ValueError("flag.service cần delivery 'tcp'")
        if self.delivery == "file" and (
            self.type != "flag" or self.flag is None or not (self.flag.file or self.flag.inject)
        ):
            raise ValueError("delivery 'file' cần flag.file")
        if self.delivery != "file" and self.flag and self.flag.file:
            raise ValueError("flag.file cần delivery 'file'")
        return self


class DefensePoints(StrictModel):
    sla: int = Field(default=10, ge=0, le=100)
    defense: int = Field(default=10, ge=0, le=100)


class DefenseConfig(StrictModel):
    """Turn-based blue-team exercise: automated attacks, then SLA + defense checks."""

    rounds: int = Field(default=3, ge=1, le=10)
    round_seconds: int = Field(default=120, ge=30, le=1800)
    attack_keys: Annotated[list[Name], Field(min_length=1, max_length=10)]
    sla: CheckSpec  # valid client still receives the service
    defense: CheckSpec  # restricted client is blocked
    points: DefensePoints = DefensePoints()


# --------------------------------------------------------------------------- #
# Root
# --------------------------------------------------------------------------- #
class Topology(StrictModel):
    api_version: Literal["cyberrange.io/v1"] = Field(alias="apiVersion")
    kind: Literal["Lab"]
    metadata: Metadata
    defaults: Defaults = Defaults()
    networks: list[Network]
    nodes: Annotated[list[Node], Field(max_length=MAX_NODES_PER_SANDBOX)]
    monitoring: Monitoring = Monitoring()
    traffic: list[TrafficProfile] = []
    attacks: list[AttackDef] = []
    defense: DefenseConfig | None = None
    challenges: list[Challenge] = []

    @model_validator(mode="after")
    def validate_scenario_mode(self) -> Topology:
        modes = {challenge.delivery for challenge in self.challenges}
        direct = modes - {"workspace"}
        if direct and modes != {"tcp"} and not modes <= {"file", "prompt"}:
            raise ValueError("Use one delivery mode per scenario: files, TCP, or workspace")
        if direct and (
            self.networks or self.attacks or self.traffic or self.monitoring.ids or self.defense
        ):
            raise ValueError("File and TCP scenarios cannot include network or defense resources")
        if not self.nodes and not direct:
            raise ValueError("Workspace scenarios require at least one node")
        return self

    # ---- helpers dùng chung --------------------------------------------- #
    def node(self, name: str) -> Node:
        return next(n for n in self.nodes if n.name == name)

    def network(self, name: str) -> Network:
        return next(n for n in self.networks if n.name == name)

    def resources_for(self, node: Node) -> Resources:
        return node.resources or self.defaults.resources
