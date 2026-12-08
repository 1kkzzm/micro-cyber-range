import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import TopologyGraph from "../components/topology/TopologyGraph";
import { MOCK_GRAPH } from "../mocks/topology";

const cytoscapeMock = vi.fn();

const mockOn = vi.fn();

vi.mock("cytoscape", () => {
  const makeInstance = () => {
    const nodesCollection = {
      forEach: vi.fn(),
      map: (fn: (n: { id: () => string; position: () => { x: number; y: number } }) => unknown) =>
        [
          { id: () => "r1", position: () => ({ x: 10, y: 20 }) },
          { id: () => "h1", position: () => ({ x: 30, y: 40 }) },
        ].map(fn),
      boundingBox: () => ({ x1: 0, y1: 0, x2: 100, y2: 100, w: 100, h: 100 }),
      positions: vi.fn(),
    };
    return {
      nodes: () => nodesCollection,
      batch: (fn: () => void) => fn(),
      fit: vi.fn(),
      resize: vi.fn(),
      width: () => 800,
      height: () => 500,
      on: (...args: unknown[]) => mockOn(...args),
      $id: () => ({ data: vi.fn() }),
      layout: () => ({ run: vi.fn() }),
      destroy: vi.fn(),
    };
  };
  return {
    __esModule: true,
    default: (opts: unknown) => {
      cytoscapeMock(opts);
      return makeInstance();
    },
  };
});

describe("TopologyGraph saved layout restoration", () => {
  beforeEach(() => {
    cytoscapeMock.mockReset();
    mockOn.mockReset();
    localStorage.clear();
  });

  it("uses preset layout when all nodes have finite saved positions", () => {
    const positions = Object.fromEntries(
      MOCK_GRAPH.nodes.map((n, i) => [n.id, { x: i * 100, y: i * 50 }]),
    );
    localStorage.setItem("cyberrange:layout:u1:sc1", JSON.stringify(positions));

    render(<TopologyGraph graph={MOCK_GRAPH} layoutKey="u1:sc1" />);

    expect(cytoscapeMock).toHaveBeenCalledTimes(1);
    const opts = cytoscapeMock.mock.calls[0][0] as { layout: { name: string } };
    expect(opts.layout.name).toBe("preset");
  });

  it("falls back to cose autoLayout when saved positions are incomplete or corrupt, and saves dragfree", () => {
    const partial = Object.fromEntries(
      MOCK_GRAPH.nodes.slice(1).map((n, i) => [n.id, { x: i * 100, y: i * 50 }]),
    );
    localStorage.setItem("cyberrange:layout:u1:sc1", JSON.stringify(partial));
    const { rerender } = render(<TopologyGraph graph={MOCK_GRAPH} layoutKey="u1:sc1" />);

    expect(cytoscapeMock).toHaveBeenCalledTimes(1);
    expect((cytoscapeMock.mock.calls[0][0] as { layout: { name: string } }).layout.name).toBe("cose");

    const dragfreeCall = mockOn.mock.calls.find(([event]) => event === "dragfree");
    expect(dragfreeCall).toBeDefined();
    (dragfreeCall![2] as () => void)();
    expect(JSON.parse(localStorage.getItem("cyberrange:layout:u1:sc1")!)).toEqual({
      r1: { x: 10, y: 20 },
      h1: { x: 30, y: 40 },
    });

    localStorage.setItem("cyberrange:layout:u1:sc1", "{not-json");
    rerender(<TopologyGraph graph={MOCK_GRAPH} layoutKey="u1:sc2" />);
    expect((cytoscapeMock.mock.calls[1][0] as { layout: { name: string } }).layout.name).toBe("cose");
  });
});
