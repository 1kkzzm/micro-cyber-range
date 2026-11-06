# ADR-0002: Data-plane bằng Linux bridge + veth (pyroute2), container `network_mode=none`

- Trạng thái: Chấp nhận · Ngày: 2026-11-09 · Người quyết định: A (INFRA)

## Bối cảnh
Step 2 chấm "programmatic scripts interfacing with Linux kernel (ip netns, veth, bridge/OVS)".
Cần cô lập tuyệt đối giữa sinh viên, cho phép trùng IP, và mirror traffic cho IDS.

## Quyết định
Mỗi network = 1 bridge không IP; mỗi interface = 1 veth do orchestrator tạo qua netlink; container
không có eth0. Firewall host dùng chain `CR-FORWARD` để vượt qua `FORWARD DROP` của Docker.

## Phương án đã cân nhắc
- Docker network (`internal: true`): nhanh để làm, nhưng không thể hiện kỹ năng kernel, khó mirror,
  Docker luôn tạo eth0 & IPAM riêng. → giữ làm fallback driver cho dev.
- Open vSwitch: mirror/VLAN native, nhưng thêm daemon + RAM + đường cong học. → mở rộng tương lai.
- Containerlab: giải pháp có sẵn, không phải sản phẩm của nhóm (rủi ro "đạo code"/thiếu phần tự làm).

## Hệ quả
+ Cô lập mạnh, trùng IP OK, mirror bằng `tc`. − Worker cần đặc quyền host netns (ADR ghi nhận ở
`docs/08` §3). − Restart container phải re-attach veth.
