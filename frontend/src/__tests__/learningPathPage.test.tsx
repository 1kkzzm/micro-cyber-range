import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import LearningPathPage from "../pages/LearningPathPage";
import { useAuth } from "../store/auth";

vi.mock("../api/hooks", () => ({
  useLearningUpdates: () => {},
  useLearningPath: () => ({
    data: [{
      title: "Fundamentals",
      labs: [
        { id: "files", title: "File Analysis", description: "Investigate an archive.", difficulty: "easy",
          mode: "files", challenges: [{ title: "Decode note", solved: true }, { title: "Find reference", solved: false }] },
        { id: "tcp", title: "TCP Line Protocol", mode: "instance", difficulty: "easy",
          challenges: [{ title: "Use the service", solved: false }] },
      ],
    }, {
      title: "Crypto",
      labs: [{ id: "cipher", title: "Cipher Notes", mode: "files", difficulty: "easy", challenges: [] }],
    }],
  }),
}));

afterEach(() => { act(() => useAuth.getState().clear()); });

it("links to complete scenarios and shows student progress at scenario level", () => {
  useAuth.getState().setUser({
    id: "account", username: "qa-user", full_name: "QA user", email: "qa@example.com",
    role: "student", is_active: true, created_at: "2026-12-01T00:00:00Z",
  });
  render(<MemoryRouter><LearningPathPage /></MemoryRouter>);
  const fundamentals = screen.getByRole("region", { name: "Fundamentals" });
  expect(within(fundamentals).getByRole("link", { name: /File Analysis/ })).toHaveAttribute("href", "/learning/labs/files");
  expect(within(fundamentals).getByText("1/2 objectives")).toBeInTheDocument();
  expect(within(fundamentals).queryByText("Decode note")).not.toBeInTheDocument();
  expect(within(fundamentals).getByRole("link", { name: /TCP Line Protocol.*Instance/ })).toBeInTheDocument();
  const nav = screen.getByRole("navigation", { name: "Learning topics" });
  fireEvent.click(within(nav).getByRole("link", { name: /Crypto/ }));
  expect(screen.queryByRole("link", { name: /File Analysis/ })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Cipher Notes/ })).toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox", { name: "Search scenarios" }), { target: { value: "absent" } });
  expect(screen.getByText("No matching scenarios")).toBeInTheDocument();
});
