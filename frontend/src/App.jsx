import { useEffect, useState } from "react";
import { getCurrentUser } from "./api/auth";
import { BrowserRouter, Routes, Route, Navigate, Outlet, Link } from "react-router-dom";
import Login from "./pages/auth/Login.jsx";
import Register from "./pages/auth/Register.jsx";
import PrivacyPolicy from "./pages/legal/PrivacyPolicy.jsx";
import TermsOfService from "./pages/legal/TermsOfService.jsx";
import Dashboard from "./pages/dashboard/Dashboard.jsx";
import CasesList from "./pages/cases/CasesList.jsx";
import Users from "./pages/admin/Users.jsx";
import Departments from "./pages/admin/Departments.jsx";
import CreateCase from "./pages/cases/CreateCase.jsx";
import MyTasks from "./pages/my-tasks/MyTasks.jsx";
import Analytics from "./pages/analytics/Analytics.jsx"

function NotFound({ authenticated }) {
  return (
    <main className="cf-dashboard cf-not-found">
      <h1><span>404</span> Page Not Found</h1>
      <p>The page you requested may have moved or the address may be incorrect.</p>
      <Link className="cf-button cf-button-primary" to={authenticated ? "/dashboard" : "/login"} replace>
        {authenticated ? "Back to Dashboard" : "Back to Login"}
      </Link>
    </main>
  );
}

function App() {
  const [session, setSession] = useState("loading");

  useEffect(() => {
    let active = true;

    async function checkSession() {
      try {
        await getCurrentUser();
        if (active) setSession("authenticated");
      } catch (error) {
        if (!active) return;
        const signedOut = error.status === 401 || error.status === 403;
        setSession(signedOut ? "guest" : "error");
      }
    }

    checkSession();
    return () => { active = false; };
  }, []);

  const authenticated = session === "authenticated";
  let content = <Outlet />;
  if (session === "loading") {
    content = <p role="status">Checking your session…</p>;
  } else if (session === "error") {
    content = (
      <div role="alert">
        <p>Unable to check your session.</p>
        <button onClick={() => window.location.reload()}>Try again</button>
      </div>
    );
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/terms" element={<TermsOfService />} />
        <Route element={content}>
          <Route element={authenticated ? <Navigate to="/dashboard" replace /> : <Outlet />}>
            <Route path="/" element={<Navigate to="/login" replace />} />
            <Route path="/login" element={<Login onLogin={() => setSession("authenticated")} />} />
            <Route path="/register" element={<Register />} />
          </Route>
          <Route element={authenticated ? <Outlet /> : <Navigate to="/login" replace />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/cases" element={<CasesList />} />
            <Route path="/admin/users" element={<Users />} />
            <Route path="/admin/departments" element={<Departments />} />
            <Route path="/cases/new" element={<CreateCase />} />
            <Route path="/my-tasks" element={<MyTasks />} />
            <Route path="/analytics" element={<Analytics />} />
          </Route>
          <Route path="*" element={<NotFound authenticated={authenticated} />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
