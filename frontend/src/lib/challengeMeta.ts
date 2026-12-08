/** Shared visual helpers for challenge category, difficulty and rating badges. */
export function categoryTone(category?: string | null): string {
  switch ((category ?? "").trim().toLowerCase()) {
    case "crypto":
      return "badge-info";
    case "reverse":
      return "badge-bad";
    case "network":
      return "badge-warn";
    case "defense":
      return "badge-ok";
    case "web":
      return "badge-info";
    case "forensics":
      return "badge-warn";
    default:
      return "badge";
  }
}

export function difficultyTone(difficulty?: string | null): string {
  switch ((difficulty ?? "").trim().toLowerCase()) {
    case "easy":
    case "beginner":
      return "badge-ok";
    case "medium":
    case "intermediate":
      return "badge-warn";
    case "hard":
    case "advanced":
      return "badge-bad";
    default:
      return "badge-info";
  }
}

export function ratingStars(rating?: number | null): string {
  if (!rating) return "—";
  return `${"★".repeat(rating)}${"☆".repeat(Math.max(0, 5 - rating))}`;
}
