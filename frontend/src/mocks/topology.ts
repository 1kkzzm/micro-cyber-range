import type { TopologyGraph } from "../api/types";

/**
 * Graph giả (scenario-02 rút gọn) để FE phát triển LabPage khi backend còn 501.
 * Lấy dữ liệu thật: POST /api/v1/scenarios/preview với nội dung YAML (đã hoạt động).
 */
export const MOCK_GRAPH: TopologyGraph = {
  sandbox_id: null,
  nodes: [
    { id: "net:lan-a", label: "lan-a\n10.20.1.0/24", kind: "network", status: "up", interfaces: [], console: "none", accessible: false },
    { id: "net:p2p-r1-r2", label: "p2p-r1-r2", kind: "network", status: "up", interfaces: [], console: "none", accessible: false },
    { id: "net:lan-b", label: "lan-b\n10.20.2.0/24", kind: "network", status: "up", interfaces: [], console: "none", accessible: false },
    { id: "r1", label: "r1", kind: "router", status: "running", interfaces: [{ name: "eth1", ip: "10.20.1.1/24", network: "lan-a" }, { name: "eth2", ip: "10.0.12.1/30", network: "p2p-r1-r2" }], console: "shell", accessible: true },
    { id: "r2", label: "r2", kind: "router", status: "running", interfaces: [{ name: "eth1", ip: "10.0.12.2/30", network: "p2p-r1-r2" }, { name: "eth2", ip: "10.20.2.1/24", network: "lan-b" }], console: "shell", accessible: true },
    { id: "h1", label: "h1", kind: "host", status: "running", interfaces: [{ name: "eth1", ip: "10.20.1.10/24", network: "lan-a" }], console: "shell", accessible: true },
    { id: "attacker", label: "attacker", kind: "attacker", status: "running", interfaces: [{ name: "eth1", ip: "10.20.1.66/24", network: "lan-a" }], console: "shell", accessible: true },
    { id: "srv1", label: "srv1", kind: "server", status: "pending", interfaces: [{ name: "eth1", ip: "10.20.2.10/24", network: "lan-b" }], console: "shell", accessible: false },
    { id: "ids", label: "ids", kind: "ids", status: "error", interfaces: [{ name: "eth1", ip: null, network: "lan-b" }], console: "shell", accessible: true },
  ],
  edges: [
    { id: "r1:eth1", source: "r1", target: "net:lan-a", label: "eth1 10.20.1.1/24" },
    { id: "r1:eth2", source: "r1", target: "net:p2p-r1-r2", label: "eth2" },
    { id: "r2:eth1", source: "r2", target: "net:p2p-r1-r2", label: "eth1" },
    { id: "r2:eth2", source: "r2", target: "net:lan-b", label: "eth2" },
    { id: "h1:eth1", source: "h1", target: "net:lan-a", label: "eth1 .10" },
    { id: "attacker:eth1", source: "attacker", target: "net:lan-a", label: "eth1 .66" },
    { id: "srv1:eth1", source: "srv1", target: "net:lan-b", label: "eth1 .10" },
    { id: "ids:eth1", source: "ids", target: "net:lan-b", label: "mirror" },
  ],
};
