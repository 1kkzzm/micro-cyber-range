import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./hooks";
import type { components } from "./schema";

export type TrainingStepInput = components["schemas"]["TrainingLabInput"];
export type LabMode = TrainingStepInput["mode"];
export type Training = components["schemas"]["TrainingOut"];
export type TrainingDraft = components["schemas"]["TrainingDraft"];

export function useTrainings(offset: number) {
  return useQuery({
    queryKey: [...qk.learning, "trainings", offset],
    queryFn: ({ signal }) => api<components["schemas"]["Page_TrainingSummary_"]>(
      `/trainings?offset=${offset}`, { signal },
    ),
    refetchOnWindowFocus: true,
  });
}

export function useTraining(id: string) {
  return useQuery({
    queryKey: [...qk.learning, "training", id],
    queryFn: ({ signal }) => api<Training>(`/trainings/${id}`, { signal }),
    refetchOnWindowFocus: true,
  });
}
