import type { LearningChallenge, LearningTopic } from "../api/types";

type ChallengeTopic = { key: string; title: string; challenges: LearningChallenge[] };

export function groupLearningChallenges(path: LearningTopic[] = []): ChallengeTopic[] {
  const topics = new Map<string, ChallengeTopic>();
  for (const { labs } of path) {
    for (const { challenges } of labs) {
      for (const challenge of challenges) {
        const title = challenge.category.trim() || "General";
        const key = title.toLowerCase();
        const group = topics.get(key);
        if (group) group.challenges.push(challenge);
        else topics.set(key, { key, title, challenges: [challenge] });
      }
    }
  }
  return [...topics.values()].sort((a, b) => a.title.localeCompare(b.title));
}
