from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"  # System Administrator
    INSTRUCTOR = "instructor"  # Instructor / Content Creator
    STUDENT = "student"  # Student / Trainee


class SandboxStatus(StrEnum):
    """Máy trạng thái sandbox — xem docs/03-architecture.md (State machine)."""

    PENDING = "pending"  # đã tạo bản ghi, chờ worker
    PROVISIONING = "provisioning"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"  # container dừng, giữ nguyên tài nguyên
    RESETTING = "resetting"  # teardown + provision lại
    DESTROYING = "destroying"
    DESTROYED = "destroyed"
    ERROR = "error"


ACTIVE_SANDBOX_STATUSES = {
    SandboxStatus.PENDING,
    SandboxStatus.PROVISIONING,
    SandboxStatus.RUNNING,
    SandboxStatus.STOPPING,
    SandboxStatus.STOPPED,
    SandboxStatus.RESETTING,
}


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ChallengeType(StrEnum):
    FLAG = "flag"
    CHECK = "check"


class AwardSource(StrEnum):
    FLAG = "flag"
    CHECK = "check"
    MANUAL = "manual"  # instructor chấm tay
