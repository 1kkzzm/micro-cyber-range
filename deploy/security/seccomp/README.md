# Seccomp profile cho node container

`node.json` (TODO(SEC) tuần 7) = Docker default seccomp profile + chặn thêm các syscall
không cần cho lab mạng:

| Chặn thêm | Lý do |
|---|---|
| `keyctl`, `add_key`, `request_key` | không dùng, từng có CVE escape |
| `bpf` | chặn load eBPF tùy ý |
| `userfaultfd` | primitive khai thác kernel phổ biến |
| `perf_event_open` | rò rỉ thông tin kernel |
| `kexec_load`, `open_by_handle_at`, `init_module`, `finit_module`, `delete_module` | escape/kernel module |
| `unshare` với `CLONE_NEWUSER` | tạo user namespace lồng |

Cách làm:
1. Tải profile mặc định: `curl -o node.json https://raw.githubusercontent.com/moby/moby/master/profiles/seccomp/default.json`
2. Xóa các syscall trên khỏi danh sách `SCMP_ACT_ALLOW`.
3. Orchestrator đọc file qua `DockerRuntime(seccomp_profile=Path("/srv/seccomp/node.json"))`.
4. Kiểm thử: `docker run --rm --security-opt seccomp=node.json cyberrange/router vtysh -c 'show version'`.
