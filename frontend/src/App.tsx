import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import AppLayout from "./components/layout/AppLayout";
import RequireRole from "./components/layout/RequireRole";
import Loading from "./components/ui/Loading";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import ScoreboardPage from "./pages/ScoreboardPage";

// Trang nặng (Cytoscape, xterm, CodeMirror) tách chunk riêng -> tải lần đầu nhanh hơn
const LabPage = lazy(() => import("./pages/LabPage"));
const LabsPage = lazy(() => import("./pages/LabsPage"));
const ScenariosPage = lazy(() => import("./pages/instructor/ScenariosPage"));
const ScenarioEditorPage = lazy(() => import("./pages/instructor/ScenarioEditorPage"));
const SandboxesPage = lazy(() => import("./pages/instructor/SandboxesPage"));
const UsersPage = lazy(() => import("./pages/admin/UsersPage"));
const SystemPage = lazy(() => import("./pages/admin/SystemPage"));
const ChallengeCatalogPage = lazy(() => import("./pages/ChallengeCatalogPage"));
const LearningPathPage = lazy(() => import("./pages/LearningPathPage"));
const LearningLabPage = lazy(() => import("./pages/LearningLabPage"));
const TrainingsPage = lazy(() => import("./pages/training/TrainingPages").then((m) => ({ default: m.TrainingsPage })));
const TrainingDetailPage = lazy(() => import("./pages/training/TrainingPages").then((m) => ({ default: m.TrainingDetailPage })));
const NewTrainingPage = lazy(() => import("./pages/training/TrainingPages").then((m) => ({ default: m.NewTrainingPage })));
const EditTrainingPage = lazy(() => import("./pages/training/TrainingPages").then((m) => ({ default: m.EditTrainingPage })));

/**
 * Bản đồ route (xem docs/03-architecture.md mục Frontend):
 *   /login                       public
 *   /                            dashboard theo role
 *   /labs/:sandboxId             topology + terminal + challenges (student & staff)
 *   /scoreboard                  leaderboard realtime
 *   /instructor/scenarios        danh sách scenario         (instructor, admin)
 *   /instructor/scenarios/new    YAML editor + preview graph (instructor, admin)
 *   /instructor/sandboxes        control panel mọi sandbox   (instructor, admin)
 *   /admin/users, /admin/system  (admin)
 */
export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireRole />}>
          <Route element={<AppLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="labs" element={<LabsPage />} />
            <Route path="labs/:sandboxId" element={<LabPage />} />
            <Route path="scoreboard" element={<ScoreboardPage />} />
            <Route path="learning-path" element={<LearningPathPage />} />
            <Route path="learning/labs/:scenarioId" element={<LearningLabPage />} />
            <Route element={<RequireRole roles={["student"]} />}>
              <Route path="challenges" element={<ChallengeCatalogPage />} />
              <Route path="trainings" element={<TrainingsPage />} />
              <Route path="trainings/:trainingId" element={<TrainingDetailPage />} />
            </Route>
            <Route element={<RequireRole roles={["instructor", "admin"]} />}>
              <Route path="instructor/trainings" element={<TrainingsPage staff />} />
              <Route path="instructor/trainings/new" element={<NewTrainingPage />} />
              <Route path="instructor/trainings/:trainingId" element={<TrainingDetailPage staff />} />
              <Route path="instructor/trainings/:trainingId/edit" element={<EditTrainingPage />} />
              <Route path="instructor/scenarios" element={<ScenariosPage />} />
              <Route path="instructor/scenarios/new" element={<ScenarioEditorPage />} />
              <Route path="instructor/scenarios/:scenarioId" element={<ScenarioEditorPage />} />
              <Route path="instructor/sandboxes" element={<SandboxesPage />} />
            </Route>
            <Route element={<RequireRole roles={["admin"]} />}>
              <Route path="admin/users" element={<UsersPage />} />
              <Route path="admin/system" element={<SystemPage />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
