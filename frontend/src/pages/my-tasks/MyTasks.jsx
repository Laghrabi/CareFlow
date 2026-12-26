import { useState, useRef, useEffect } from "react";
import Pagination from "../../components/common/Pagination";
import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import Notifications from "../../components/common/Notifications";
import StatCard from "../../components/common/StatCard";
import TaskBlockers from "../../components/cases/TaskBlockers";
import { EditTaskForm, ReassignTaskForm } from "../../components/cases/WorkflowForms";
import {
  completeTask, getTasks, isUnfinished, reassignTask, startTask, taskStatuses, updateTask, workflowMemberships,
} from "../../api/tasks";
import { getDepartments } from "../../api/auth";
import { getMyTasksOverview } from "../../api/workflowAnalytics";
import "../../styles/Dashboard.css";
import "../../styles/MyTasks.css";

export default function MyTasks() {
  const [showNotifications, setShowNotifications] = useState(false);
  const [notificationStatus, setNotificationStatus] = useState("loading");
  const [notificationRetry, setNotificationRetry] = useState(0);
  const [readStatus, setReadStatus] = useState({});

  const [profile, setProfile] = useState();
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [departments, setDepartments] = useState([]);
  const [success, setSuccess] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("unfinished");
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);

  const [stats, setStats] = useState(null);
  const [statsMessage, setStatsMessage] = useState("Loading statistics…");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;

    getMyTasksOverview({ signal })
      .then((data) => {
        if (signal.aborted) return;
        setStats(data);
        setStatsMessage("");
      })
      .catch((error) => { if (!signal.aborted) setStatsMessage(error.message); });

    getTasks({ signal })
      .then((data) => { if (!signal.aborted) setTasks(data); })
      .catch((error) => { if (!signal.aborted) setError(error.message); })
      .finally(() => { if (!signal.aborted) setLoading(false); });

    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    let active = true;
    getDepartments().then((data) => {
      if (active && Array.isArray(data)) setDepartments(data);
    }).catch(() => { /* Department IDs remain available as a fallback. */ });
    return () => { active = false; };
  }, []);

  const memberships = workflowMemberships(profile);
  const query = search.trim().toLowerCase();
  const visibleTasks = tasks?.filter((task) =>
    (status === "unfinished" ? isUnfinished(task) : !status || task.status === status) &&
    [task.title, task.description, `#${task.case}`].some((value) => value.toLowerCase().includes(query))
  ) ?? [];
  visibleTasks.sort((first, second) => {
    if (!first.due_at) return second.due_at ? 1 : 0;
    if (!second.due_at) return -1;
    return Date.parse(first.due_at) - Date.parse(second.due_at);
  });

  function refreshTasks() {
    setError("");
    setLoading(true);
    setRefresh((version) => version + 1);
  }

  async function changeTask(task, action, message) {
    if (busy.current || loading) return;
    busy.current = true;
    setSaving(true);
    setSuccess("");
    setError("");
    try {
      const updated = await action(task?.id);
      if (task) {
        setTasks((current) => updated.current_assignee === profile.id
          ? current.map((item) => item.id === updated.id ? updated : item)
          : current.filter((item) => item.id !== updated.id));
      }
      setSuccess(message);
      refreshTasks();
      return true;
    } catch (error) {
      setError(error.message);
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  const notificationButton = useRef(null);

  function retryNotifications() {
    setNotificationStatus("loading");
    setNotificationRetry((attempt) => attempt + 1);
  }

  return (
    <div className="cf-dashboard cf-my-tasks">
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

        <main className="cf-main my-tasks-main">
          <section
            className="my-tasks-stats"
            aria-label="Task statistics"
          >
            <StatCard
              label="DUE TODAY"
              icon="schedule"
              color="green"
              value={stats?.due_today ?? "—"}
              description={statsMessage || "Tasks scheduled"}
            />

            <StatCard
              label="IN PROGRESS"
              icon="autorenew"
              color="beige"
              value={stats?.in_progress ?? "—"}
              description={statsMessage || "Actively executing"}
            />

            <StatCard
              label="BLOCKED TASKS"
              icon="error_outline"
              color="amber"
              value={stats?.blocked_tasks ?? "—"}
              description={statsMessage || "Dependency pause"}
              warning
            />

            <StatCard
              label="COMPLETED TODAY"
              icon="task_alt"
              color="green"
              value={stats?.completed_today ?? "—"}
              description={statsMessage || "Tasks completed"}
            />
          </section>

          <h1>My Tasks</h1>
          {success && <p role="status">{success}</p>}
          <section
            className="my-tasks-filters"
            aria-label="Task filters"
          >
            <div className="my-tasks-search">
              <span
                className="material-symbols-outlined"
                aria-hidden="true"
              >
                search
              </span>

              <input
                id="tasks-search"
                name="tasks-search"
                type="search"
                placeholder="Search by task name, case ID, or keyword..."
                aria-label="Search tasks"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>

            <select id="tasks-status" name="tasks-status" aria-label="Filter by status" value={status}
              onChange={(event) => setStatus(event.target.value)}>
              <option value="unfinished">Unfinished tasks</option>
              <option value="">All tasks</option>
              {Object.entries(taskStatuses).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>

            <button
              type="button"
              aria-label="Refresh tasks"
              disabled={loading || saving}
              onClick={refreshTasks}
            >
              <span
                className="material-symbols-outlined"
                aria-hidden="true"
              >
                refresh
              </span>
            </button>
          </section>

          <section className="my-tasks-list" aria-label="Assigned tasks, earliest deadline first">
            {loading && <p role="status">Loading tasks…</p>}
            {saving && <p role="status">Saving task…</p>}
            {error && <p role="alert">{error}</p>}
            <Pagination key={`${search}:${status}`} items={visibleTasks}>
              {(pageTasks) => (
              <ul className="my-tasks-records">
                {pageTasks.map((task) => {
                  const department = departments.find(({ id }) => id === task.assigned_department);
                  const canAct = profile?.id === task.current_assignee &&
                    memberships.some((membership) => membership.department_id === task.assigned_department);
                  return (
                    <li key={task.id}>
                      <h2>{task.title}</h2>
                      <p>Case #{task.case} · {department?.name ?? `Department #${task.assigned_department}`} · {taskStatuses[task.status]}</p>
                      <p>{task.due_at ? `Due ${new Date(task.due_at).toLocaleString()}` : "No deadline"}
                        {task.is_overdue && " · Overdue"}</p>
                      {task.description && <p>{task.description}</p>}
                      <div className="my-task-actions">
                        {canAct && task.status === "assigned" && (
                          <button type="button" className="cf-small-button" disabled={saving || loading}
                            aria-label={`Start task: ${task.title}`}
                            onClick={() => changeTask(task, startTask, "Task started.")}>Start task</button>
                        )}
                        {canAct && ["assigned", "in_progress"].includes(task.status) && (
                          <button type="button" className="cf-small-button" disabled={saving || loading}
                            aria-label={`Complete task: ${task.title}`}
                            onClick={() => changeTask(task, completeTask, "Task completed.")}>Complete task</button>
                        )}
                      </div>
                      <TaskBlockers task={task} canAct={canAct} disabled={saving || loading} refresh={refresh}
                        onSave={(action, message) => changeTask(null, action, message)} />
                      {canAct && isUnfinished(task) && (
                        <>
                          <EditTaskForm task={task} disabled={saving || loading}
                            onSave={(body) => changeTask(task, (id) => updateTask(id, body), "Task updated.")} />
                          <ReassignTaskForm task={task} departments={departments} disabled={saving || loading}
                            onSave={(body) => changeTask(task, (id) => reassignTask(id, body), "Task reassigned.")} />
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
              )}
            </Pagination>
            {tasks && !loading && !visibleTasks.length && <p className="my-tasks-queue" role="status">
              {tasks.length ? "No tasks match these filters." : "No tasks are assigned to you."}
            </p>}
          </section>
        </main>
      </div>
    </div>
  );
}
