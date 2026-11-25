# PR: docs/c13-c14-design-adrs

Refs #70 (C13 — Apache Guacamole), Refs #93 (C14 — WireGuard VPN)

Nhánh tài liệu tách từ `main` (`fe551e6`). Không sửa code của Role A hay B; chỉ gồm hai ADR nháp và kết quả spike WireGuard UDP để A/B review và chốt giao diện tích hợp trước khi implement.

## Thay đổi

| File | Nội dung |
|---|---|
| `docs/adr/0006-wireguard-vpn.md` | Thiết kế WireGuard VPN trong netns sandbox (`kind: vpn`), cô lập hai sandbox trùng IP, DNAT UDP qua veth transit `/30`, hợp đồng đề xuất cho A/B |
| `docs/adr/0007-guacamole-remote-desktop.md` | Thiết kế Guacamole (`guacd` `--profile gui`), đường nối `api` ↔ `docker exec` `socat` không phá `network_mode=none`, bảo mật credential và `guacamole-common-js` |

## Kiểm chứng

- Spike WireGuard UDP trong VM (`ip netns` `wg-sba`/`wg-sbb` trùng `10.0.1.0/24` + `wg-cli`): handshake thành công, ping tới sandbox A `0%` loss (`0.382/0.477/0.609 ms`), ép client `AllowedIPs = 0.0.0.0/0` tới sandbox B và host đều bị DROP `100%` bởi firewall phía server trong netns, dọn sạch 0 tài nguyên mồ côi. Log đã lọc key lưu ngoài repo tại `~/c-tools/data/spike_c14_wireguard.txt`.
- Hook pre-commit (`trailing-whitespace`, `end-of-file-fixer`, `detect-private-key`) pass.

## Giải thích

- Vì sao chưa implement code C13/C14: cả hai đều cần thống nhất kiến trúc với A6/B8 (`NodeKind.VPN`, cấp UDP port, nơi giữ credential/cấu hình GUI và teardown ở B8). Làm rõ thiết kế + kiểm chứng kỹ thuật trước bằng ADR và spike giúp tránh sửa nhầm file của Role A/B.
