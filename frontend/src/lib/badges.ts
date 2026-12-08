/** Maps lab or challenge difficulty strings to semantic HTB badge classes. */
export function difficultyBadge(difficulty?: string | null): string {
  const key = (difficulty ?? "").toLowerCase();
  if (key === "easy" || key === "beginner") return "badge-ok";
  if (key === "medium" || key === "intermediate") return "badge-warn";
  if (key === "hard" || key === "advanced") return "badge-bad";
  return "badge-info";
}
