"""Import tất cả model để Alembic autogenerate thấy đầy đủ metadata."""

from .activity import AttackRun, AuditLog, DefenseRound, IdsAlert
from .enums import AwardSource, ChallengeType, JobStatus, SandboxStatus, UserRole
from .refresh_token import UsedRefreshToken
from .sandbox import LabOperation, Sandbox, SandboxNode
from .scenario import Assignment, Challenge, Scenario
from .scoring import Award, CheckResult, Submission
from .training import Training, TrainingEnrollment, TrainingLab
from .user import User

__all__ = [
    "Assignment",
    "AttackRun",
    "AuditLog",
    "Award",
    "AwardSource",
    "Challenge",
    "ChallengeType",
    "CheckResult",
    "DefenseRound",
    "IdsAlert",
    "JobStatus",
    "LabOperation",
    "Sandbox",
    "SandboxNode",
    "SandboxStatus",
    "Scenario",
    "Submission",
    "Training",
    "TrainingEnrollment",
    "TrainingLab",
    "UsedRefreshToken",
    "User",
    "UserRole",
]
