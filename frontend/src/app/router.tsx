import { Navigate, Route, Routes, useParams } from 'react-router-dom'
import { ChatLayout } from '../layouts/ChatLayout.tsx'
import { AdminLayout } from '../layouts/AdminLayout.tsx'
import { OverviewPage } from '../features/overview/OverviewPage.tsx'
import { ChatPage } from '../features/chat/ChatPage.tsx'
import { DocumentListPage } from '../features/knowledge/DocumentListPage.tsx'
import { KnowledgeDetailPage } from '../features/knowledge/KnowledgeDetailPage.tsx'
import { KnowledgeListPage } from '../features/knowledge/KnowledgeListPage.tsx'
import { Login } from '../pages/Login.tsx'
import { AiPage } from '../features/admin/AiPage.tsx'
import { MonitorPage } from '../features/admin/MonitorPage.tsx'
import { QaPage } from '../features/admin/QaPage.tsx'
import { SettingsPage } from '../features/admin/SettingsPage.tsx'
import { TasksPage } from '../features/admin/TasksPage.tsx'
import { UsersPage } from '../features/admin/UsersPage.tsx'
import { RequireAuth } from '../RequireAuth.tsx'
import { RequireAdmin, RoleHome, SessionGate } from '../session.tsx'

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/" element={<RoleHome />} />
      <Route path="/knowledge" element={<Navigate to="/admin/knowledge" replace />} />
      <Route path="/knowledge/:id" element={<LegacyKnowledgeRedirect />} />
      <Route
        element={
          <RequireAuth>
            <SessionGate />
          </RequireAuth>
        }
      >
        <Route element={<ChatLayout />}>
          <Route path="/chat" element={<ChatPage />} />
        </Route>
        <Route element={<RequireAdmin />}>
          <Route element={<AdminLayout />}>
            <Route path="/admin" element={<OverviewPage />} />
            <Route path="/admin/knowledge" element={<KnowledgeListPage />} />
            <Route path="/admin/knowledge/:id" element={<KnowledgeDetailPage />} />
            <Route path="/admin/documents" element={<DocumentListPage />} />
            <Route path="/admin/tasks" element={<TasksPage />} />
            <Route path="/admin/ai" element={<AiPage />} />
            <Route path="/admin/qa" element={<QaPage />} />
            <Route path="/admin/users" element={<UsersPage />} />
            <Route path="/admin/monitor" element={<MonitorPage />} />
            <Route path="/admin/settings" element={<SettingsPage />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<RoleHome />} />
    </Routes>
  )
}

function LegacyKnowledgeRedirect() {
  const params = useParams()
  return <Navigate to={`/admin/knowledge/${params.id ?? ''}`} replace />
}
