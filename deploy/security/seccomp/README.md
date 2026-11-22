# Seccomp profile cho node container

`node.json` = Docker default seccomp profile (Docker Engine 29.1.3) + chặn thêm các syscall không cần cho
lab mạng. File được **sinh tự động** — đừng sửa tay, sửa `gen_node_profile.py` rồi chạy lại:

```bash
curl -fsSLo /tmp/default.json https://raw.githubusercontent.com/moby/moby/docker-v29.1.3/vendor/github.com/moby/profiles/seccomp/default.json
python deploy/security/seccomp/gen_node_profile.py /tmp/default.json   # kiểm tra SHA256 trước khi sinh
```

| Chặn thêm (kể cả khi node có capability tương ứng) | Lý do |
|---|---|
| `keyctl`, `add_key`, `request_key` | không dùng, từng có CVE escape |
| `bpf`, `perf_event_open` | load eBPF tùy ý / rò rỉ thông tin kernel |
| `userfaultfd` | primitive khai thác kernel phổ biến |
| `kexec_load`, `kexec_file_load`, `init_module`, `finit_module`, `delete_module` | thay kernel / nạp module |
| `open_by_handle_at` | "shocker" — đọc file của host qua file handle |
| `mount`, `umount2`, `pivot_root`, `setns` | lab mạng không cần; dùng để thoát namespace |
| `unshare`/`clone` với `CLONE_NEWUSER` | tạo user namespace lồng (root giả) |
| `clone3` → `ENOSYS` | seccomp không đọc được flag trong struct của clone3; glibc tự dùng `clone` |

Lý do chính: profile mặc định **mở** nhóm `bpf/mount/setns/unshare/clone` cho container có `CAP_SYS_ADMIN`
— node router có cap này (FRR zebra).

Orchestrator tự dùng file: `DockerRuntime` tìm `ORCH_SECCOMP_PROFILE` → `/srv/seccomp/node.json`
(mount trong worker) → `deploy/security/seccomp/node.json`. Kiểm thử: `sudo ./scripts/test_hardening.sh`.

Nguồn profile gốc: Docker/Moby (Apache-2.0).
