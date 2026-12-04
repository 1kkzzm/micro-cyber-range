import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import ScenarioEditorPage from "../pages/instructor/ScenarioEditorPage";

vi.mock("../components/topology/TopologyGraph", () => ({
  default: () => <div>Sơ đồ xem trước</div>,
}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function renderEditor() {
  // JSDOM has no text layout; CodeMirror measures DOM ranges when painting its caret.
  vi.spyOn(document, "createRange").mockImplementation(() => Object.assign(new Range(), {
    getClientRects: () => [],
    getBoundingClientRect: () => new DOMRect(),
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/instructor/scenarios/new"]}>
        <Routes>
          <Route path="/instructor/scenarios/new" element={<ScenarioEditorPage />} />
          <Route path="/instructor/scenarios" element={<h1>Danh sách kịch bản</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("textbox");
}

it("prevents unsent edits during a save and restores the draft after a failed request", async () => {
  let reply!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => { reply = resolve; });
  const fetch = vi.fn()
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(Response.json({}, { status: 201 }));
  vi.stubGlobal("fetch", fetch);
  const editor = renderEditor();
  expect(editor).toHaveAttribute("contenteditable", "true");
  fireEvent.paste(editor, { clipboardData: { getData: () => "# Ghi chú của giảng viên\n" } });
  expect(editor).toHaveTextContent("Ghi chú của giảng viên");
  const save = screen.getByRole("button", { name: "Lưu" });
  fireEvent.click(save);
  await waitFor(() => expect(save).toBeDisabled());
  expect(editor).toHaveAttribute("contenteditable", "false");
  fireEvent.paste(editor, { clipboardData: { getData: () => "# Gõ khi đang lưu\n" } });
  expect(editor).not.toHaveTextContent("Gõ khi đang lưu");

  await act(async () => reply(Response.json({ detail: "Thử lại" }, { status: 503 })));
  expect(await screen.findByText(/Lỗi: Thử lại/)).toBeVisible();
  expect(editor).toHaveAttribute("contenteditable", "true");
  fireEvent.click(save);
  expect(await screen.findByRole("heading", { name: "Danh sách kịch bản" })).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[0][1].body).toContain("Ghi chú của giảng viên");
  expect(fetch.mock.calls[1][1].body).toBe(fetch.mock.calls[0][1].body);
});

it("shows validation and preview results only for the current YAML", async () => {
  let reply!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => { reply = resolve; });
  const fetch = vi.fn((url: string) => url.endsWith("/validate")
    ? Promise.resolve(Response.json({ valid: true, node_count: 2, network_count: 1 }))
    : pending.then((response) => response.clone()));
  vi.stubGlobal("fetch", fetch);
  const editor = renderEditor();

  fireEvent.click(screen.getByRole("button", { name: "Kiểm tra YAML" }));
  expect(await screen.findByText(/Hợp lệ/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Xem sơ đồ" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  fireEvent.paste(editor, { clipboardData: { getData: () => "# Bản nháp đã thay đổi\n" } });
  expect(screen.queryByText(/Hợp lệ/)).not.toBeInTheDocument();

  await act(async () => reply(Response.json({ nodes: [], links: [] })));
  expect(await screen.findByRole("button", { name: "Xem sơ đồ" })).toBeEnabled();
  expect(screen.queryByText("Sơ đồ xem trước")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Xem sơ đồ" }));
  expect(await screen.findByText("Sơ đồ xem trước")).toBeVisible();
});
