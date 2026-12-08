import { fireEvent, render, screen } from "@testing-library/react";
import { parse } from "yaml";
import AddChallengeForm from "../pages/instructor/AddChallengeForm";

function enterChallenge() {
  fireEvent.change(screen.getByLabelText("Key"), { target: { value: "worksheet" } });
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Network worksheet" } });
  fireEvent.change(screen.getByLabelText("Rating (1–5)"), { target: { value: "4" } });
  fireEvent.change(screen.getByLabelText("Flag configuration (YAML)"), {
    target: { value: `sha256: ${"a".repeat(64)}` },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add to draft" }));
}

it.each([
  { existing: "", count: 1 },
  { existing: "challenges:\n  - {key: existing, title: Existing challenge}\n", count: 2 },
])("adds the challenge to a YAML draft with $count resulting entries", ({ existing, count }) => {
  const add = vi.fn();
  const close = vi.fn();
  render(<AddChallengeForm text={`# Keep this comment\nmetadata: {name: workshop}\n${existing}`} add={add} close={close} disabled={false} />);

  enterChallenge();
  expect(close).toHaveBeenCalledOnce();
  const yaml = add.mock.calls[0][0] as string;
  expect(yaml).toContain("# Keep this comment");
  const challenges = parse(yaml).challenges;
  expect(challenges).toHaveLength(count);
  expect(challenges.at(-1)).toMatchObject({ key: "worksheet", title: "Network worksheet", type: "flag", rating: 4 });
});

it("keeps the draft open if the entered key is already in use", () => {
  const add = vi.fn();
  const close = vi.fn();
  render(<AddChallengeForm text="challenges: [{key: worksheet}]" add={add} close={close} disabled={false} />);

  enterChallenge();
  expect(screen.getByRole("alert")).toHaveTextContent("A challenge already uses this key.");
  expect(add).not.toHaveBeenCalled();
  expect(close).not.toHaveBeenCalled();
});

it("generates strings that retain their type in YAML 1.1", () => {
  const add = vi.fn();
  render(<AddChallengeForm text={"# Preserve the draft\nmetadata: {name: workshop}\n"} add={add} close={vi.fn()} disabled={false} />);

  fireEvent.change(screen.getByLabelText("Key"), { target: { value: "on" } });
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "No" } });
  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "On" } });
  fireEvent.change(screen.getByLabelText("Type"), { target: { value: "check" } });
  fireEvent.change(screen.getByLabelText("Check configuration (YAML)"), {
    target: { value: "kind: file_contains\nnode: host1\npath: /tmp/status.txt\nexpect_regex: off" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add to draft" }));

  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  const yaml = add.mock.calls[0][0] as string;
  expect(yaml).toContain("# Preserve the draft");
  expect(parse(yaml, { version: "1.1" }).challenges[0]).toMatchObject({
    key: "on", title: "No", category: "On", check: { expect_regex: "off" },
  });
});
