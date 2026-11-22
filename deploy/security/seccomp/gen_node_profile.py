"""Sinh `node.json` = Docker default seccomp profile + chặn thêm syscall nguy hiểm cho node lab.

Nguồn: Docker default profile (Apache-2.0, © Docker/Moby authors) — bản vendor trong moby
tag `docker-v29.1.3` (khớp Docker Engine 29.1.x dùng khi phát triển):
    https://raw.githubusercontent.com/moby/moby/docker-v29.1.3/vendor/github.com/moby/profiles/seccomp/default.json

Chạy lại khi nâng Docker (nhớ cập nhật SOURCE_URL + SOURCE_SHA256):
    curl -fsSLo /tmp/default.json <SOURCE_URL>
    python deploy/security/seccomp/gen_node_profile.py /tmp/default.json

Vì sao cần: profile mặc định chỉ chặn các syscall này với container KHÔNG có capability tương ứng.
Node router có CAP_SYS_ADMIN (FRR zebra) nên được mở thêm cả nhóm bpf/mount/setns/unshare/clone
mọi namespace — đúng các primitive dùng để thoát container. node.json đóng lại chúng cho MỌI node.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

SOURCE_URL = (
    "https://raw.githubusercontent.com/moby/moby/docker-v29.1.3/"
    "vendor/github.com/moby/profiles/seccomp/default.json"
)
SOURCE_SHA256 = "01536f1d1df938ae611eba20d6349e0de7a99b6ecdee1549427a0b01b8301e28"
OUT = Path(__file__).with_name("node.json")

CLONE_NEWUSER = 0x10000000
ENOSYS = 38

# Không bao giờ cho phép, kể cả khi container có capability tương ứng.
BLOCK = {
    "bpf",  # load eBPF tùy ý vào kernel
    "perf_event_open",  # rò rỉ thông tin kernel, nhiều CVE
    "open_by_handle_at",  # "shocker" escape đọc file host qua file handle
    "init_module",  # nạp kernel module
    "finit_module",
    "delete_module",
    "kexec_load",  # thay kernel
    "kexec_file_load",
    "keyctl",  # keyring kernel, từng có CVE escape
    "add_key",
    "request_key",
    "userfaultfd",  # primitive khai thác race trong kernel
    "mount",  # lab mạng không cần mount (AppArmor cũng deny)
    "umount2",
    "pivot_root",
    "setns",  # nhảy sang namespace khác qua fd
}
# Xử lý riêng bằng rule có điều kiện bên dưới.
SPECIAL = {"clone", "clone3", "unshare"}


def build(default: dict) -> dict:
    prof = copy.deepcopy(default)
    rules = []
    for r in prof["syscalls"]:
        if r["action"] == "SCMP_ACT_ALLOW":
            caps = r.get("includes", {}).get("caps", [])
            drop = set(BLOCK)
            # Rule mở clone/clone3/unshare không điều kiện cho CAP_SYS_ADMIN -> bỏ, thay bằng rule dưới.
            if "CAP_SYS_ADMIN" in caps and not r.get("args"):
                drop |= SPECIAL
            names = [n for n in r["names"] if n not in drop]
            if not names:
                continue
            r["names"] = names
        elif r["names"] == ["clone3"] and r["action"] == "SCMP_ACT_ERRNO":
            # Mặc định: clone3 -> ENOSYS chỉ với container KHÔNG có CAP_SYS_ADMIN.
            # clone3 truyền flag qua struct trong bộ nhớ nên seccomp không lọc được flag
            # -> trả ENOSYS cho MỌI node; glibc tự quay về clone() (lọc được).
            r.pop("excludes", None)
        rules.append(r)

    masked_no_userns = {
        "index": 0,
        "value": CLONE_NEWUSER,
        "valueTwo": 0,
        "op": "SCMP_CMP_MASKED_EQ",
    }
    rules += [
        {
            # Container có CAP_SYS_ADMIN vẫn clone được (fork/thread, namespace khác),
            # trừ CLONE_NEWUSER. Arg 0 là flags trên x86/arm (s390 đảo thứ tự -> loại trừ).
            "names": ["clone"],
            "action": "SCMP_ACT_ALLOW",
            "args": [masked_no_userns],
            "includes": {"caps": ["CAP_SYS_ADMIN"]},
            "excludes": {"arches": ["s390", "s390x"]},
            "comment": "cyberrange: clone cho CAP_SYS_ADMIN nhưng cấm CLONE_NEWUSER",
        },
        {
            # unshare: cho phép mọi flag trừ CLONE_NEWUSER (flag khác vẫn cần CAP_SYS_ADMIN
            # theo kernel). Chặn kỹ thuật "unshare -U" để có root giả trong user namespace.
            "names": ["unshare"],
            "action": "SCMP_ACT_ALLOW",
            "args": [masked_no_userns],
            "comment": "cyberrange: unshare nhưng cấm CLONE_NEWUSER",
        },
    ]
    prof["syscalls"] = rules
    return prof


def allowed_anywhere(prof: dict) -> set[str]:
    return {n for r in prof["syscalls"] if r["action"] == "SCMP_ACT_ALLOW" for n in r["names"]}


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if src is None:
        raise SystemExit(f"Dùng: python {Path(__file__).name} <default.json tải từ {SOURCE_URL}>")
    raw = src.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE_SHA256:
        raise SystemExit(f"SHA256 không khớp ({digest}) — tải đúng bản của SOURCE_URL chưa?")
    prof = build(json.loads(raw))
    leaked = (BLOCK & allowed_anywhere(prof)) - SPECIAL
    assert not leaked, f"vẫn còn cho phép: {leaked}"
    # newline="\n": luôn ghi LF kể cả khi chạy trên Windows (repo dùng LF)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(prof, indent=1, ensure_ascii=False) + "\n")
    print(f"-> {OUT} ({len(prof['syscalls'])} rule)")


if __name__ == "__main__":
    main()
