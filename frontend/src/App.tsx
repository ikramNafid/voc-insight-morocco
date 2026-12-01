import { Route, Routes } from "react-router-dom";
import { RequireAdmin, RequireCompany, RequireRole } from "@/components/Guards";
import AdminLayout from "@/layouts/AdminLayout";
import CompanyLayout from "@/layouts/CompanyLayout";
import Landing from "@/pages/Landing";
import { Forgot, Login, Register, Reset } from "@/pages/Auth";
import Onboarding from "@/pages/Onboarding";
import Dashboard from "@/pages/Dashboard";
import DataSources from "@/pages/DataSources";
import Connectors from "@/pages/Connectors";
import FeedbackExplorer from "@/pages/FeedbackExplorer";
import Reviews from "@/pages/Reviews";
import NlpPage from "@/pages/Nlp";
import Recommendations from "@/pages/Recommendations";
import HistoryPage from "@/pages/History";
import SettingsPage from "@/pages/Settings";
import { AdminAudit, AdminCompanies, AdminCompanyDetail, AdminDashboard, AdminModels, AdminMonitoring, AdminUsers } from "@/pages/admin/Admin";
import { NotFound } from "@/pages/NotFound";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/forgot-password" element={<Forgot />} />
      <Route path="/reset-password" element={<Reset />} />

      <Route path="/app" element={<RequireCompany />}>
        <Route path="onboarding" element={<Onboarding />} />
        <Route element={<CompanyLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="feedbacks" element={<FeedbackExplorer />} />
          <Route path="reviews" element={<Reviews />} />
          <Route path="data-sources" element={<DataSources />} />
          <Route path="connectors" element={<Connectors />} />
          <Route path="nlp" element={<NlpPage />} />
          <Route path="recommendations" element={<Recommendations />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Route>

      <Route path="/admin" element={<RequireAdmin />}>
        <Route element={<AdminLayout />}>
          <Route index element={<AdminDashboard />} />
          <Route path="companies" element={<AdminCompanies />} />
          <Route path="companies/:id" element={<AdminCompanyDetail />} />
          <Route path="users" element={<AdminUsers />} />
          <Route path="monitoring" element={<AdminMonitoring />} />
          <Route path="models" element={<AdminModels />} />
          <Route path="audit" element={<AdminAudit />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
