import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import AppLayout from "./components/layout/AppLayout";
import RequireRole from "./components/layout/RequireRole";
import Loading from "./components/ui/Loading";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import NotFoundPage from "./pages/NotFoundPage";
import ScoreboardPage from "./pages/ScoreboardPage";

// Trang nặng (Cytoscape, xterm, CodeMirror) tách chunk riêng -> tải lần đầu nhanh hơn
const LabPage = lazy(() => import("./pages/LabPage"));
const ScenariosPage = lazy(() => import("./pages/instructor/ScenariosPage"));
const ScenarioEditorPage = lazy(() => import("./pages/instructor/ScenarioEditorPage"));
const ScenarioProgressPage = lazy(() => import("./pages/instructor/ScenarioProgressPage"));
const SandboxesPage = lazy(() => import("./pages/instructor/SandboxesPage"));
const UsersPage = lazy(() => import("./pages/admin/UsersPage"));
const SystemPage = lazy(() => import("./pages/admin/SystemPage"));
const AuditLogPage = lazy(() => import("./pages/admin/AuditLogPage"));
const ChallengeCatalogPage = lazy(() => import("./pages/ChallengeCatalogPage"));
const LearningPathPage = lazy(() => import("./pages/LearningPathPage"));
const LearningLabPage = lazy(() => import("./pages/LearningLabPage"));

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
        <Route path="/login" element={<LoginPage key="login" />} />
        <Route path="/register" element={<LoginPage key="register" registering />} />
        <Route element={<RequireRole />}>
          <Route element={<AppLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="labs/:sandboxId" element={<LabPage />} />
            <Route path="scoreboard" element={<ScoreboardPage />} />
            <Route element={<RequireRole roles={["student"]} />}>
              <Route path="challenges" element={<ChallengeCatalogPage />} />
              <Route path="learning-path" element={<LearningPathPage />} />
              <Route path="learning/labs/:scenarioId" element={<LearningLabPage />} />
            </Route>
            <Route element={<RequireRole roles={["instructor", "admin"]} />}>
              <Route path="instructor/scenarios" element={<ScenariosPage />} />
              <Route path="instructor/scenarios/new" element={<ScenarioEditorPage />} />
              <Route path="instructor/scenarios/:scenarioId" element={<ScenarioEditorPage />} />
              <Route
                path="instructor/scenarios/:scenarioId/progress"
                element={<ScenarioProgressPage />}
              />
              <Route path="instructor/sandboxes" element={<SandboxesPage />} />
            </Route>
            <Route element={<RequireRole roles={["admin"]} />}>
              <Route path="admin/users" element={<UsersPage />} />
              <Route path="admin/system" element={<SystemPage />} />
              <Route path="admin/audit" element={<AuditLogPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
