import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import AppLayout from "../components/layout/AppLayout";

afterEach(() => vi.unstubAllGlobals());

it("checks confirmation locally and returns to sign-in with only the username filled", async () => {
  const request = vi.fn().mockResolvedValue(Response.json({ username: "linh" }, { status: 201 }));
  vi.stubGlobal("fetch", request);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/register"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const password = crypto.randomUUID();
  const fill = (name: string, value: string) =>
    fireEvent.change(screen.getByLabelText(name), { target: { value } });
  fill("Username", "linh");
  fill("Email", "linh@example.org");
  fill("Password", password);
  fill("Confirm password", password + "x");
  const submit = screen.getByRole("button", { name: "Create account" });
  fireEvent.click(submit);
  expect(screen.getByRole("alert")).toHaveTextContent("do not match");
  expect(request).not.toHaveBeenCalled();
  fill("Confirm password", password);
  fireEvent.click(submit);
  expect(await screen.findByRole("status")).toHaveTextContent("Account created");
  expect(screen.getByLabelText("Username")).toHaveValue("linh");
  expect(screen.getByLabelText("Password")).toHaveValue("");
  expect(request).toHaveBeenCalledTimes(1);
  expect(request.mock.calls[0][0]).toBe("/api/v1/auth/register");
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({
    username: "linh",
    email: "linh@example.org",
    full_name: "",
    password,
  });
});

it("closes mobile navigation on Escape and after choosing a page", () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AppLayout />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const toggle = screen.getByRole("button", { name: "Open navigation" });
  const labs = screen.getByRole("link", { name: "My labs" });
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(labs, { key: "Escape" });
  expect(toggle).toHaveFocus();
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  fireEvent.click(labs);
  expect(toggle).toHaveAttribute("aria-expanded", "false");
});
