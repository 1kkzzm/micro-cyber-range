# S1 · Xác nhận môi trường phát triển của Role C

- GitHub: `@tranphat246`. [Issue #26](https://github.com/1kkzzm/micro-cyber-range/issues/26)
- VMware `cyberrange-dev`: Ubuntu 24.04.5 LTS, 4 vCPU, 8 GiB RAM cấu hình,
  Docker Engine 29.10.0, Compose 5.8.0, uv 0.13.9, Node 22.23.5.
- Đã xác nhận pre-commit có trong checkout của VM và chạy thử ở checkout riêng
  từ `origin/main` tại `fe551e6` ngày 28/11/2026.

```bash
export PATH="$HOME/.local/bin:$PATH"
make install && make test
```

Exit code 0. Python 3.12.3, 27 test backend pass (coverage 85%), 71 test
orchestrator pass (3 ca privileged nằm ngoài `make test`), 7 test frontend pass.

Chạy lại ngày 29/11/2026 trên Ubuntu 24.04.5 LTS từ commit `89c16e0`.
`pre-commit install` thành công trong checkout thử. Bản ghi pseudo-TTY của
`make install && make test` kết thúc với exit 0. Ảnh bên dưới trích các dòng
lệnh và kết quả từ bản ghi đó.

![Kết quả make test của Role C trên Ubuntu](../report/data/role-c/s1-make-test.png)
Log cài npm báo 9 advisory mức vừa trên lockfile đã có. Số liệu này cần triage
riêng với nhóm khi review dependency.

Còn điền họ tên/MSSV từ thông tin của thành viên và gắn ảnh minh chứng theo issue.
S1 chung cần đủ xác nhận của bốn thành viên.
