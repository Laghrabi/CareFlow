import { useState, useRef, useEffect } from "react";
import { Link } from "react-router-dom";
import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import Notifications from "../../components/common/Notifications";
import StatCard from "../../components/common/StatCard";
import { workflowMemberships } from "../../api/tasks";
import { getDashboardStats } from "../../api/workflowAnalytics";
import "../../styles/Dashboard.css";

function formatDeadline(value) {
  if (typeof value !== "string" || !value.trim()) {
    return "Deadline unavailable";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Deadline unavailable";
  }

  return date.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export default function Dashboard() {
  const [profile, setProfile] = useState();
  const [showNotifications, setShowNotifications] = useState(false);
  const [notificationStatus, setNotificationStatus] = useState("loading");
  const [notificationRetry, setNotificationRetry] = useState(0);
  const [readStatus, setReadStatus] = useState({});

  const [stats, setStats] = useState(null);
  const [statsMessage, setStatsMessage] = useState("Loading statistics…");

  useEffect(() => {
    const controller = new AbortController();

    async function loadStats() {
      try {
        const data = await getDashboardStats({ signal: controller.signal });
        if (!controller.signal.aborted) {
          setStats(data);
          setStatsMessage("");
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setStatsMessage(error.message);
        }
      }
    }
    loadStats();
    return () => controller.abort();
  }, []);

  const notificationButton = useRef(null);

  const isLoadingNotifications = notificationStatus === "loading";

  const isSavingNotification =
    Object.values(readStatus).includes("saving");

  const attentionTasks = stats?.attention_tasks;
  const assignedTasks = stats?.assigned_tasks;
  const departmentWorkload = stats?.department_workload;

  function retryNotifications() {
    setNotificationStatus("loading");
    setNotificationRetry((attempt) => attempt + 1);
  }

  return (
    <div className="cf-dashboard">

      <Sidebar />

      <div className="cf-page">

        <Topbar onProfileLoaded={setProfile}>
          <Notifications
            showNotifications={showNotifications}
            setShowNotifications={setShowNotifications}
            notificationButton={notificationButton}
            notificationStatus={notificationStatus}
            setNotificationStatus={setNotificationStatus}
            notificationRetry={notificationRetry}
            retryNotifications={retryNotifications}
            readStatus={readStatus}
            setReadStatus={setReadStatus}
          />
        </Topbar>

        <main className="cf-main">

          <section className="cf-hero">
            <div className="cf-hero-copy">
              <div className="cf-hero-eyebrow">
                <span>Shift Overview</span>
              </div>

              <h1>CareFlow Dashboard</h1>

              <p>
                Monitor hospital workflows, cases, tasks,
                and notifications.
              </p>
            </div>

            <div className="cf-hero-actions">
              <button
                type="button"
                className="cf-button cf-button-muted"
                disabled={
                  isLoadingNotifications ||
                  isSavingNotification
                }
                onClick={() => {
                  setShowNotifications(true);
                  retryNotifications();
                  notificationButton.current?.focus({
                    preventScroll: true,
                  });
                }}
              >
                <span
                  className="material-symbols-outlined"
                  aria-hidden="true"
                >
                  sync
                </span>
                Refresh Notifications
              </button>

              {workflowMemberships(profile).length > 0 && (
                <Link
                  to="/cases/new"
                  className="cf-button cf-button-primary"
                >
                  <span
                    className="material-symbols-outlined"
                    aria-hidden="true"
                  >
                    add_circle
                  </span>
                  Initiate New Case
                </Link>
              )}
            </div>
          </section>

          <section className="cf-stats" aria-label="Dashboard statistics" aria-live="polite">
            <StatCard
              label="ACTIVE CASES"
              icon="folder_open"
              color="green" 
              value={stats?.active_cases ?? "—"}
              description={statsMessage}
            />

            <StatCard
              label="PENDING TASKS"
              icon="pending_actions"
              color="beige"
              value={stats?.pending_tasks ?? "—"}
              description={statsMessage}
            />

            <StatCard
              label="BLOCKED / OVERDUE"
              icon="warning"
              color="amber"
              value={stats?.blocked_or_overdue ?? "—"}
              description={statsMessage}
              warning
            />

            <StatCard
              label="COMPLETED TODAY"
              icon="task_alt"
              color="green"
              value={stats?.completed_today ?? "—"}
              description={statsMessage}
            />
          </section>

          <div className="cf-content-grid">

            <section className="cf-attention-section" aria-live="polite">
              <div className="cf-section-heading">
                <div className="cf-section-title">
                  <span className="material-symbols-outlined cf-amber-icon">
                    bolt
                  </span>
                  <h2>Tasks Needing Immediate Attention</h2>
                </div>
              </div>

              {attentionTasks?.length > 0 ? (
                attentionTasks.map((task) => (
                  <article key={task.id} className="cf-work-card">
                    <div className="cf-work-card-body">
                      <div className="cf-card-tags">
                        <span className="cf-tag cf-tag-amber">Status: {task.status}</span>
                        <span className="cf-tag cf-tag-amber">Case priority: {task.case__priority}</span>
                      </div>
                      <h3>{task.title}</h3>
                    </div>
                    <div className="cf-work-card-footer">
                      <div className="cf-work-meta">
                        <span className="material-symbols-outlined" aria-hidden="true">
                          schedule
                        </span>
                        <strong>{formatDeadline(task.due_at)}</strong>
                      </div>
                    </div>
                  </article>
                ))
              ) : (
                <p className="cf-task-search-empty">
                  {statsMessage || (attentionTasks
                    ? "No tasks need immediate attention."
                    : "Attention task data unavailable.")}
                </p>
              )}

              <Link to="/my-tasks" className="cf-view-all">
                View All Tasks
                <span
                  className="material-symbols-outlined"
                  aria-hidden="true"
                >
                  arrow_forward
                </span>
              </Link>
            </section>

            <section className="cf-assigned-section" aria-live="polite">
              <div className="cf-section-heading">
                <div className="cf-section-title">
                  <span className="material-symbols-outlined cf-green-icon">
                    assignment_ind
                  </span>
                  <h2>Tasks I've Assigned</h2>
                </div>
              </div>

              {assignedTasks?.length > 0 ? (
                assignedTasks.map((task) => (
                  <article key={task.id} className="cf-assigned-card">
                    <div className="cf-assigned-card-top">
                      <h3>{task.title}</h3>
                    </div>
                    <div className="cf-detail-rows">
                      {Number.isInteger(task.current_assignee_id) && (
                        <div>
                          <span>ASSIGNEE</span>
                          <strong>Assignee #{task.current_assignee_id}</strong>
                        </div>
                      )}
                      <div>
                        <span>STATUS</span>
                        <strong>{task.status}</strong>
                      </div>
                      <div>
                        <span>DEADLINE</span>
                        <strong>{formatDeadline(task.due_at)}</strong>
                      </div>
                    </div>
                  </article>
                ))
              ) : (
                <p className="cf-task-search-empty">
                  {statsMessage || (assignedTasks
                    ? "No assigned tasks."
                    : "Assigned task data unavailable.")}
                </p>
              )}
            </section>
          </div>

          <section className="cf-departments" aria-live="polite">
            <div className="cf-departments-heading">
              <div>
                <h2>Department Workload &amp; Handoff Pulse</h2>
                <p>Active task counts by department</p>
              </div>
            </div>

            {departmentWorkload?.length > 0 ? (
              <div className="cf-department-grid">
                {departmentWorkload.map((department) => (
                  <article key={department.department_id} className="cf-department-card">
                    <div className="cf-department-name">
                      <strong>{department.name}</strong>
                    </div>
                    <div className="cf-department-count">
                      <strong>{department.active_tasks}</strong>
                      <span>{department.active_tasks === 1 ? "Active task" : "Active tasks"}</span>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p className="cf-task-search-empty">
                {statsMessage || (departmentWorkload
                  ? "No departments returned."
                  : "Department workload data unavailable.")}
              </p>
            )}
          </section>

          <nav
            className="cf-footer-links cf-compact-legal"
            aria-label="Legal"
          >
            <Link to="/privacy">Privacy</Link>
            <span aria-hidden="true">•</span>
            <Link to="/terms">Terms</Link>
          </nav>
        </main>
      </div>
    </div>
  );
}
