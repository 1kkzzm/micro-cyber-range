# ADR-0001: Modular monolith (API + Celery worker) thay vì microservices

- Trạng thái: Chấp nhận · Ngày: 2026-11-09 · Người quyết định: cả nhóm

## Bối cảnh
Spec cho phép "microservices hoặc clean monolith, loose coupling". Ngân sách RAM idle < 2.5 GB tính
cả platform; nhóm 4 người, 8 tuần.

## Quyết định
2 process Python: `api` (FastAPI) và `worker` (Celery + beat nhúng). Virtualization Engine là package
riêng `orchestrator/` không phụ thuộc backend; Scoring là service module + Celery queue riêng.

## Phương án đã cân nhắc
- Microservices (api, orchestrator-svc, scoring-svc, gateway-svc): ranh giới rõ hơn nhưng +RAM,
  +hợp đồng gRPC/HTTP, +công tích hợp.
- Một process duy nhất (không Celery): đơn giản nhưng provision 10–15 s chặn request; không đạt
  "API < 200 ms"; spec yêu cầu Celery + Redis.

## Hệ quả
+ Ít RAM, dễ debug, 1 image backend. + Ranh giới module vẫn kiểm chứng được (orchestrator test độc lập).
− Scale ngang từng phần khó hơn (không cần cho đồ án single-node).
