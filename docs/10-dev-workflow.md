# 10 — Quy trình làm việc (CONTRIBUTING)

## 1. Chuẩn bị máy (1 lần)

```bash
# Ubuntu 22.04/24.04 (khuyến nghị VM 4 vCPU / 8 GB RAM / 40 GB disk nếu máy thật là Windows/macOS)
sudo apt update && sudo apt install -y git make curl openssl iproute2 iptables tcpdump
# Docker Engine: https://docs.docker.com/engine/install/ubuntu/
sudo usermod -aG docker $USER && newgrp docker
# uv (Python)
curl -LsSf https://astral.sh/uv/install.sh | sh
# Node 22 (cả nhóm cần — ai cũng làm UI cho mảng của mình)
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs

git clone <repo> && cd micro-cyber-range
make install          # uv sync + npm ci
make test             # phải xanh trước khi làm gì khác
uv tool install pre-commit && pre-commit install
```

## 2. Chạy khi phát triển

| Bạn làm | Chạy |
|---|---|
| Backend | `make dev-up` (API :8000 hot-reload, Postgres, Redis, worker) → `http://localhost:8000/docs` |
| Frontend | `make dev-up` + `make fe` → `http://localhost:5173` (proxy sang :8000). Không có backend? Mở `/labs/demo` để xem `MOCK_GRAPH` |
| Orchestrator | `uv run crange validate ...` (không cần root); `sudo -E uv run crange up ...` (cần root) |
| Node images | `./images/build-all.sh <tên>` rồi `docker run --rm -it --network none cyberrange/<tên> sh` |

Tạo admin dev: đặt `CR_BOOTSTRAP_ADMIN_PASSWORD` trong `.env` trước khi `make dev-up`.

## 3. Git

- Nhánh chính: `main` (protected: cấm push thẳng, cần PR + 1 approve + CI xanh).
- Nhánh làm việc: `<loại>/<số-issue>-<mô-tả-ngắn>` — ví dụ `feat/12-linux-bridge-driver`,
  `fix/31-sandbox-quota`, `docs/55-report-ch6`.
- Commit theo **Conventional Commits**: `feat(orchestrator): attach veth into container netns`,
  `fix(api): 409 when sandbox not running`, `test(scoring): leaderboard tie-break`, `docs: ...`.
- PR **nhỏ** (< 400 dòng), mô tả theo template, link issue (`Closes #12`).
- Merge bằng **"Rebase and merge"** để giữ nguyên từng commit của từng người (bằng chứng đóng góp).
- **Commit & push ít nhất mỗi ngày làm việc** — spec dùng commit log để đánh giá cá nhân.
- Tag: `v0.5-alpha` (checkpoint giữa kỳ), `v1.0.0` (nộp cuối).

## 4. Review checklist

- [ ] Đúng phạm vi issue, không lẫn thay đổi khác
- [ ] Có test; CI xanh; coverage không giảm
- [ ] Không có secret, không `print` debug, không comment code chết
- [ ] Lỗi được xử lý rõ ràng (HTTP code đúng, rollback ở orchestrator)
- [ ] Tên biến/hàm rõ nghĩa; docstring cho hàm public
- [ ] Doc/OpenAPI/types frontend đã cập nhật nếu đổi hợp đồng
- [ ] Người review **hiểu** được code (nếu không → yêu cầu giải thích/viết lại)

## 5. Quy ước code

| | Python | TypeScript |
|---|---|---|
| Format/lint | `ruff format`, `ruff check` (line 100) | Prettier, ESLint |
| Type | type hint đầy đủ cho hàm public | `strict: true` |
| Đặt tên | `snake_case`, class `PascalCase` | `camelCase`, component `PascalCase` |
| Comment | tiếng Việt hoặc Anh, giải thích **vì sao** | idem |
| TODO | `# TODO(NET|LAB|ACCESS|SEC) [Step N]: ...` | `// TODO(LAB) [Step N]: ...` |

Tìm việc còn lại của mình: `grep -rn "TODO(NET)" .` (thay `LAB`, `ACCESS`, `SEC`) — hoặc lọc issue theo nhãn role trên GitHub.

## 6. Công thức (how-to)

**Thêm endpoint**: schema in/out (`app/schemas`) → logic trong `app/services` → route mỏng trong
`app/api/routes` → test → `make openapi` → `npm run gen:api` → hook trong `frontend/src/api/hooks.ts`.

**Thêm cột/bảng**: sửa model → `make migration m="..."` → đọc file migration → test.

**Thêm loại node**: `NodeKind` + `CAPS_BY_KIND` + `images/<kind>/Dockerfile` + `build-all.sh` +
màu trong `frontend/src/components/topology/graphStyle.ts` + `docs/05`.

**Thêm loại check**: `CheckKind` + nhánh trong `checks.plan_check` + test + `docs/05` §9.

**Thêm attack**: script trong `images/attacker/scripts/` (dùng `_lib.sh`) + rule trong
`images/ids/rules/local.rules` + khai báo trong YAML scenario.

## 7. Sử dụng AI (bắt buộc tuân thủ — spec mục 7)

- Chỉ dùng để **tra cú pháp và debug**. Không dán nguyên yêu cầu Step vào AI rồi commit kết quả.
- Mọi dòng bạn commit, bạn phải giải thích được khi vấn đáp — **không giải thích được = 0 điểm phần đó**.
- Skeleton ban đầu của repo (khung thư mục, schema, interface, TODO) phải được **ghi nhận rõ trong
  báo cáo** là phần khởi tạo, và cả nhóm phải đọc hiểu nó trước khi bắt đầu code.
