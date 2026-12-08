export function learningLabLink(scenarioId: string, challenge?: string) {
  return `/learning/labs/${scenarioId}${challenge ? `?${new URLSearchParams({ challenge })}` : ""}`;
}

export function sandboxChallengeLink(sandboxId: string, challenge?: string, context?: URLSearchParams) {
  return `/labs/${sandboxId}${context?.size ? `?${context}` : ""}${challenge ? `#challenge-${challenge}` : ""}`;
}
