# PR: feat/64-docker-proxy-acl

Closes #64 (C7: docker-socket-proxy, kiểm chứng quyền tối thiểu của API)

**Chồng lên `feat/62-terminal-proxy`**: bảng quyền dựa trên những lời gọi Docker thực tế của terminal (C5) và readiness (C2).

## Thay đổi

| File | Nội dung |
|---|---|
| `deploy/docker-proxy/haproxy.cfg.template` (mới) | ACL HAProxy riêng: chỉ `GET /_ping`, `GET /version`, `POST /containers/cr-<sid6>-<node>/exec`, `POST /exec/<id>/start\|resize`, `GET /exec/<id>/json`; còn lại 403 |
| `docker-compose.yml` | `docker-proxy` mount template trên đè lên template của image; bỏ biến `CONTAINERS/EXEC/POST/INFO` |
| `scripts/probe_docker_proxy.py` (mới) | Chạy trong container api, in bảng method/path, mong đợi, thực tế |
| `docs/08-security.md` | T5 cập nhật; thêm §6 (bảng trước/sau); thêm mục vào checklist Step 9 |
| `docs/03-architecture.md` | Sơ đồ: "docker-proxy (chỉ exec vào sandbox)" |

## Kiểm chứng

`docker compose exec -T -e PROBE_TARGET=cr-abc123-h1 api python - < scripts/probe_docker_proxy.py`, với `cr-abc123-h1` là container alpine `--network none` đóng vai container sandbox.

**Trước** (cấu hình cũ `CONTAINERS=1 EXEC=1 POST=1 INFO=1`): `SỐ DÒNG SAI: 10`. Trong đó có:
- `POST /containers/create (privileged, mount /)` → **201**. API tạo được container privileged mount `/` của host; container thử đã được xóa ngay từ host.
- `POST /containers/<platform>/exec` → **201**. API exec được vào `cyberrange-postgres-1`.
- `kill`/`start` container, `GET /containers/json`, `/info`, `/events` đều được phép.

**Sau** (ACL mới): mọi dòng OK, `SỐ DÒNG SAI: 0`. Bảng đầy đủ ở `docs/08-security.md` §6.

**Terminal và readiness vẫn chạy với ACL mới** (`verify_c5.py` qua Nginx, node trỏ tới `cr-abc123-h1`):

```
readiness: {"status":"ready","db":"ok","redis":"ok","docker":"ok"}
echo + unicode: True | TERM: b'TERM=xterm-256color\r\n/ # \x1b[6n'
resize (frame text) 100x30 -> stty size: True
dán JSON (frame binary) tới shell nguyên vẹn: True | kích thước vẫn 100x30: True
round-trip 1 phím qua Nginx (100 mẫu): p50=1.56ms p95=2.90ms
đang chạy top    : 1 S    sleep infinity | 15 S    /bin/sh | 23 S    sleep 300 | 24 S    top -d 1
sau khi đóng tab : 1 S    sleep infinity | 23 S    sleep 300 | 24 Z    [top]
gõ exit -> close code 1000 shell đã đóng
vim ghi file /tmp/c5.txt: 'xin chao tu vim\n'
```

`docker compose config -q` hợp lệ. CI cục bộ: lint, test (79 backend, coverage 89%; 13 orchestrator; 4 frontend), build, openapi, gen:api đều PASS.

**Chưa kiểm chứng:** container sandbox do orchestrator (A6/B8) tạo thật. Tên theo `naming.container_name()` là `cr-<sid6>-<node>`, khớp regex của ACL. Node có tên ngoài quy tắc DSL (`^[a-z][a-z0-9-]{0,19}$`) sẽ bị chặn, và đó là chủ ý.

## Giải thích

**Vì sao cấu hình cũ nguy hiểm.** Image `tecnativa/docker-socket-proxy` chia quyền theo nhóm path (`/containers`, `/exec`, ...) và một công tắc `POST` chung cho mọi phương thức ghi. Endpoint tạo exec nằm dưới `/containers/<id>/exec`, nên muốn có terminal thì phải bật `CONTAINERS=1` và `POST=1`. Hai công tắc này đồng thời mở luôn `POST /containers/create`, `start`, `kill`, `DELETE` và exec vào **bất kỳ** container nào. Proxy khi đó gần như vô dụng: API (vốn không có quyền gì) bị chiếm thì vẫn tạo được một container `--privileged` mount `/`, tức chiếm host; hoặc exec vào `worker` (đang giữ `docker.sock` và chạy root ở host network).

**Vì sao viết ACL riêng thay vì dùng biến môi trường.** Biến môi trường không đủ chi tiết để chỉ cho exec mà không cho create. Template của image là HAProxy thuần, nên mount một template thay thế cùng đường dẫn. Entrypoint của image vẫn chạy như cũ (thay `${BIND_CONFIG}` rồi chạy HAProxy).

**Từng quy tắc.**
- `METH_GET p_ping`, `METH_GET p_version`: `/health/ready` gọi `ping`. Docker SDK 7 tự gọi `/version` khi tạo client để dò phiên bản API. `METH_GET` của HAProxy khớp cả GET lẫn HEAD.
- `METH_POST p_exec_create`: chỉ container có tên `cr-<6 hex>-<tên node>`. Regex lấy theo `orchestrator/naming.py` và `NAME_RE` của DSL. Container của platform (`cyberrange-*`) không khớp nên bị chặn.
- `METH_POST p_exec_run` (`start`, `resize`) và `METH_GET p_exec_json` (`inspect`): exec ID là 64 ký tự hex. Proxy không biết exec thuộc container nào, nhưng exec chỉ tạo được trong container sandbox ở bước trước.
- `http-request deny` ở cuối: mọi thứ không khớp đều bị chặn (mặc định từ chối).

**Vì sao regex dùng `path,url_dec` và neo `^...$`.**
- Giải mã URL trước khi so khớp, để `%2F` không giấu được dấu `/`.
- Neo cả hai đầu, và lớp ký tự của tên không có `/`, nên không ghép thêm `/../` được.
- Probe có thử `/containers/cr-abc123-h1%2F..%2Fcyberrange-postgres-1/exec`: cấu hình cũ cho qua (Docker trả 404), ACL mới chặn 403.

**Giới hạn còn lại.**
- API vẫn exec được vào **mọi** container sandbox, kể cả của sinh viên khác. Việc kiểm tra quyền theo sandbox nằm ở tầng ứng dụng (C3: `_open`, C6: tra `SandboxNode`), không ở proxy.
- Worker vẫn có `docker.sock` đầy đủ: đó là thành phần đặc quyền duy nhất theo thiết kế (docs/08 §3, phần của A).

## Cập nhật sau review

- **`deploy/docker-proxy/haproxy.cfg.template`**:
  - Thêm `timeout tunnel 1h` trong khối `defaults` để khớp `proxy_read_timeout 1h` của Nginx, tránh việc phiên terminal idle quá 10 phút bị HAProxy cắt ngang theo `timeout client/server 10m`.
  - Siết regex prefix version trên cả 5 dòng ACL từ `^(/v[\d\.]+)?/` thành `^(/v[0-9]+\.[0-9]+)?/` để tránh khớp chuỗi sai dạng `/v..`.
- **`scripts/probe_docker_proxy.py`**:
  - Sửa type annotation của `rows` thành `list[tuple[str, str, str, str]]`, bọc các probe trong `try ... finally: api.close()`, tính `failed` và thoát với `SystemExit(1 if failed else 0)`.
  - Bổ sung 3 probe phải bị chặn: `HEAD /containers/json`, `POST /v1.45/containers/<sandbox>/../../containers/json`, và `POST /v../containers/<sandbox>/exec`.
- **`docs/08-security.md` (§6)**: bổ sung 2 giới hạn thực tế của T5 (phạm vi sandbox do tầng ứng dụng C3/C6 kiểm tra; HAProxy lọc ở mức method + URL path, không parse JSON body của `exec` và `GET /exec/<id>/json` yêu cầu biết trước exec ID 64-hex).
- **Lưu ý kiểm chứng**: chưa chạy lại `scripts/probe_docker_proxy.py` trên stack sống; việc chạy lại thực hiện ở Pha C sau khi rebase.
