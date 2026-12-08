class OrchestratorError(Exception):
    """Base error cho mọi lỗi của orchestrator."""


class TopologyValidationError(OrchestratorError):
    """Topology YAML sai cú pháp hoặc vi phạm ràng buộc ngữ nghĩa.

    `errors` là list các thông điệp dễ đọc, trả thẳng về cho UI của instructor.
    """

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


class ProvisionError(OrchestratorError):
    """Lỗi trong lúc dựng sandbox. Engine phải rollback trước khi raise."""


class AppArmorUnavailable(ProvisionError):
    """Daemon lab không thể xác nhận hỗ trợ AppArmor trước khi thay đổi sandbox."""


class TeardownError(OrchestratorError):
    """Lỗi khi dọn dẹp. Phải log lại tài nguyên mồ côi để `cleanup_orphans` xử lý."""


class NetworkError(OrchestratorError):
    """Lỗi thao tác mạng (bridge/veth/route/tc) trong network driver."""
