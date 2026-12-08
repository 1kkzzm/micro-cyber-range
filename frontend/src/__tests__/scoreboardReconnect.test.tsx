import { act, render } from "@testing-library/react";
import ScoreboardPage from "../pages/ScoreboardPage";

const refetch = vi.hoisted(() => vi.fn());
vi.mock("../api/hooks", () => ({
  useScoreboard: () => ({ refetch }),
  useScenarios: () => ({ data: undefined }),
}));
vi.mock("../api/client", () => ({ api: async () => ({ ticket: "fixture" }) }));

it("refreshes the scoreboard after reconnecting without waiting for another award", async () => {
  vi.useFakeTimers();
  const sockets: Socket[] = [];
  class Socket {
    onopen?: () => void;
    onclose?: (event: CloseEvent) => void;
    onmessage?: (event: MessageEvent) => void;
    constructor() { sockets.push(this); }
    close() { this.onclose?.(new CloseEvent("close", { code: 1000 })); }
  }
  vi.stubGlobal("WebSocket", Socket);
  const view = render(<ScoreboardPage />);
  try {
    await act(async () => {});
    sockets[0].onopen?.();
    expect(refetch).not.toHaveBeenCalled();
    sockets[0].onmessage?.(new MessageEvent("message", { data: '{"type":"stream.ready"}' }));
    expect(refetch).toHaveBeenCalledTimes(1);
    sockets[0].close();
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(sockets).toHaveLength(2);
    sockets[1].onopen?.();
    expect(refetch).toHaveBeenCalledTimes(1);
    sockets[1].onmessage?.(new MessageEvent("message", { data: '{"type":"stream.ready"}' }));
    expect(refetch).toHaveBeenCalledTimes(2);
    for (const data of ["null", "[]", '{"type":false}']) {
      sockets[1].onmessage?.(new MessageEvent("message", { data }));
    }
    expect(refetch).toHaveBeenCalledTimes(2);
    sockets[1].onmessage?.(new MessageEvent("message", { data: '{"type":"score.updated"}' }));
    expect(refetch).toHaveBeenCalledTimes(3);
  } finally {
    view.unmount();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
