# Lối tắt cho team. `make help` để xem danh sách.
.DEFAULT_GOAL := help
COMPOSE := docker compose -f docker-compose.yml -f docker-compose.dev.yml

help: ## Danh sách lệnh
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n",$$1,$$2}'

install: ## Cài dependency Python (uv) + Node
	uv sync --all-packages
	cd frontend && npm ci

dev-up: ## Chạy stack dev (API hot reload :8000)
	$(COMPOSE) up -d --build

dev-down: ## Dừng stack dev
	$(COMPOSE) down

fe: ## Chạy frontend dev server (Vite :5173)
	cd frontend && npm run dev

images: ## Build image node sandbox
	./images/build-all.sh

lint: ## Ruff + ESLint
	uv run ruff check backend orchestrator scripts
	uv run ruff format --check backend orchestrator scripts
	cd frontend && npm run lint

fmt: ## Tự format code
	uv run ruff check --fix backend orchestrator scripts
	uv run ruff format backend orchestrator scripts
	cd frontend && npm run format

test: ## Unit test (không cần root/Docker)
	cd backend && uv run pytest
	uv run --package cyberrange-backend pytest tests/unit
	uv run --package cyberrange-orchestrator pytest orchestrator/tests
	cd frontend && npm test -- --run

test-privileged: ## Integration test orchestrator (cần sudo + Docker + images)
	sudo -E env PATH=$$PATH uv run --package cyberrange-orchestrator pytest orchestrator/tests -m privileged -v

openapi: ## Xuất docs/api/openapi.{json,yaml}
	uv run python scripts/export_openapi.py

migration: ## Tạo migration mới: make migration m="mo ta"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

bench: ## Benchmark provisioning time + RAM (cần stack đang chạy)
	uv run python scripts/bench_provision.py --topology topologies/scenario-01-waf-sqli/topology.yaml --runs 5 --measure-idle

isolation: ## Kiểm thử isolation 2 sandbox (cần sudo)
	sudo ./scripts/test_isolation.sh

cleanup: ## Dọn mọi tài nguyên sandbox mồ côi
	sudo ./scripts/cleanup_orphans.sh
