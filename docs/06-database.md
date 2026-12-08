# 06 — Cơ sở dữ liệu (ERD)

> Nguồn sự thật: `backend/app/models/` và `backend/alembic/versions/`.
> Owner: **B (LAB)**; bảng scoring/attack/alert: **D (SEC)**.

## 1. ERD

```mermaid
erDiagram
  users |o--o{ scenarios : "author"
  users ||--o{ assignments : "student"
  users ||--o{ sandboxes : "owns"
  users ||--o{ submissions : "submits"
  users ||--o{ awards : "earns"
  scenarios ||--o{ challenges : "has"
  scenarios ||--o{ assignments : "assigned in"
  scenarios ||--o{ sandboxes : "instantiated as"
  sandboxes ||--|{ sandbox_nodes : "contains"
  sandboxes ||--o{ lab_operations : "records"
  sandboxes ||--o{ submissions : ""
  sandboxes ||--o{ check_results : ""
  sandboxes ||--o{ awards : ""
  sandboxes ||--o{ attack_runs : ""
  sandboxes ||--o{ ids_alerts : ""
  challenges ||--o{ submissions : ""
  challenges ||--o{ check_results : ""
  challenges ||--o{ awards : ""

  users {
    uuid id PK
    string username UK
    string email UK
    string full_name
    string password_hash
    enum role "admin|instructor|student"
    bool is_active
    int token_version
    timestamptz created_at
  }
  scenarios {
    uuid id PK
    string slug UK "= metadata.name"
    string title
    text description
    string difficulty
    text topology_yaml
    string assets_dir
    int version
    bool is_published
    string learning_topic
    int learning_order
    timestamptz first_published_at
    uuid author_id FK
    timestamptz created_at
    timestamptz updated_at
  }
  challenges {
    uuid id PK
    uuid scenario_id FK
    string key "UK(scenario_id,key)"
    string title
    text description
    int points
    enum type "flag|check"
    string category
    string difficulty
    int rating
    timestamptz first_published_at
    bool release_tracked
    json spec "flag.inject / check / hints"
    int order
  }
  assignments {
    uuid id PK
    uuid scenario_id FK
    uuid student_id FK "UK(scenario_id,student_id)"
    uuid assigned_by
    timestamptz due_at
    timestamptz created_at
  }
  sandboxes {
    uuid id PK
    uuid scenario_id FK
    int scenario_version
    uuid owner_id FK
    enum status "pending..destroyed|error"
    bool needs_cleanup
    bool cleanup_blocked
    string celery_task_id
    json runtime_state "SandboxState của orchestrator"
    float provision_seconds
    text error_message
    timestamptz created_at
    timestamptz started_at
    timestamptz expires_at
    timestamptz destroyed_at
  }
  sandbox_nodes {
    uuid id PK
    uuid sandbox_id FK
    string name "UK(sandbox_id,name)"
    string kind
    string container_name
    string status
    bool student_access
  }
  lab_operations {
    uuid id PK
    uuid sandbox_id FK
    string action
    string node "nullable"
    string status
    int attempts
    timestamptz retry_at
    text error_message
    timestamptz created_at
    timestamptz updated_at
  }
  submissions {
    uuid id PK
    uuid sandbox_id FK
    uuid challenge_id FK
    uuid user_id FK
    string submitted_digest "sha256"
    bool is_correct
    timestamptz submitted_at
  }
  check_results {
    uuid id PK
    uuid sandbox_id FK
    uuid challenge_id FK
    bool passed
    text detail
    int duration_ms
    timestamptz checked_at
  }
  awards {
    uuid id PK
    uuid sandbox_id FK "UK(sandbox_id,challenge_id)"
    uuid challenge_id FK
    uuid user_id FK
    int points
    enum source "flag|check|manual"
    timestamptz awarded_at
  }
  attack_runs {
    uuid id PK
    uuid sandbox_id FK
    string attack_key
    string kind "attack|traffic"
    enum status "queued|running|succeeded|failed|cancelled"
    json params
    uuid triggered_by
    string celery_task_id
    int exit_code
    text output
    timestamptz created_at
    timestamptz started_at
    timestamptz finished_at
  }
  ids_alerts {
    uuid id PK
    uuid sandbox_id FK
    timestamptz ts
    string signature
    int signature_id
    int severity
    string src_ip
    int src_port
    string dest_ip
    int dest_port
    string proto
    json raw
  }
  audit_logs {
    uuid id PK
    uuid user_id
    string action
    string target_type
    string target_id
    json detail
    timestamptz created_at
  }
  used_refresh_tokens {
    string jti_hash PK
    timestamptz expires_at
  }
```

## 2. Quyết định thiết kế

Bổ sung C2: `used_refresh_tokens(jti_hash varchar(64) PRIMARY KEY, expires_at timestamptz NOT NULL)`.
Khóa chính là SHA-256 của `jti`, bảo đảm mỗi refresh token chỉ dùng một lần; không lưu JWT.
Index `ix_used_refresh_tokens_expires_at` hỗ trợ xóa dấu vết đã hết hạn. Bảng độc lập với user,
tồn tại trong volume PostgreSQL cùng các bảng khác, không phụ thuộc Redis.
Migration `0002_used_refresh_tokens.py` (`c2d4e6f80123`); thiết kế, chuyển đổi token cũ và
giới hạn phục hồi backup ở [ADR-0008](adr/0008-durable-refresh-revocation.md).

| Quyết định | Lý do |
|---|---|
| **UUID** làm khóa chính | Không lộ số lượng; dùng làm `sandbox_id` để sinh tên kernel và HMAC flag |
| Lưu `topology_yaml` nguyên văn trong `scenarios` | Tái lập sandbox chính xác theo version; challenges là bản "chiếu" để query |
| `challenges.spec` là JSON | Spec check đa hình theo `kind`; không cần bảng con |
| **Không lưu flag** | Flag = HMAC(secret, sandbox_id:key), tính lại khi verify. Chỉ lưu `sha256` của bài nộp để audit |
| `awards` UNIQUE(sandbox, challenge) | Cộng điểm idempotent, kể cả khi check chạy song song |
| `sandbox.runtime_state` JSON | Snapshot bridge/veth/container để teardown; cleanup vẫn dựa vào label/prefix nếu mất |
| Soft delete user (`is_active`) | Giữ lịch sử điểm & audit |
| Enum native Postgres | Ràng buộc ở DB; Alembic sinh `CREATE TYPE` |
| `ON DELETE CASCADE` từ sandbox | Xóa sandbox → xóa node, submission, alert… ; scenario là `RESTRICT` |

## 3. Index (đã khai báo)

`users.username`, `scenarios.slug`, `challenges.scenario_id`, `assignments.(scenario_id|student_id)`,
`sandboxes.(scenario_id|owner_id|status)`, `sandbox_nodes.sandbox_id`, `submissions.(sandbox_id|challenge_id)`,
`check_results.sandbox_id`, `awards.(sandbox_id|user_id)`, `attack_runs.sandbox_id`,
`ids_alerts.(sandbox_id|ts)`, `audit_logs.(user_id|created_at)`, `used_refresh_tokens.expires_at`.

Migrations hiện có (`backend/alembic/versions/`):
`0001_initial_schema` → `0002_used_refresh_tokens` → `0003_lab_operations` → `0004_lab_cleanup_monitor` → `0005_sandbox_lifecycle_revision` → `0006_learning_progress` → `0007_challenge_release` → `0008_user_token_version`.

## 4. Quy trình migration

```bash
# sửa model trong backend/app/models/*.py, rồi:
make migration m="add xyz"                 # = alembic revision --autogenerate
# MỞ FILE MIGRATION RA ĐỌC — autogenerate không bắt được đổi tên cột / enum value mới
cd backend && uv run alembic upgrade head  # áp dụng local
```

- Container `api` tự chạy `alembic upgrade head` khi khởi động.
- Thêm giá trị enum trên Postgres: `op.execute("ALTER TYPE sandbox_status ADD VALUE 'x'")`.
- `downgrade()` của `0001` không xóa các `ENUM TYPE` trên Postgres — TODO(LAB) bổ sung
  `sa.Enum(name=...).drop(op.get_bind())` nếu cần downgrade sạch.
