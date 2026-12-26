import { Fragment, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Pagination from "../../components/common/Pagination";
import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import Notifications from "../../components/common/Notifications";
import StatCard from "../../components/common/StatCard";
import TaskBlockers from "../../components/cases/TaskBlockers";
import { EditCaseForm, ReassignTaskForm } from "../../components/cases/WorkflowForms";
import { closeCase, createCaseComment, getCase, getCaseComments, getCases, updateCase } from "../../api/cases";
import {
  cancelTask, createTask, getAssignableStaff, isUnfinished, reassignTask,
  taskPayload, taskStatuses, workflowMemberships,
} from "../../api/tasks";
import { getDepartments } from "../../api/auth";
import { getCasesOverview } from "../../api/workflowAnalytics";
import "../../styles/Dashboard.css";
import "../../styles/CasesList.css";
import "../../styles/CreateCase.css";

const priorities = { low: "Low", medium: "Medium", high: "High", urgent: "Urgent" };
const cards = [
  ["cases_created_today", "CASES CREATED TODAY", "add_circle", "green"],
  ["open_cases", "OPEN CASES", "folder_open", "beige"],
  ["blocked_cases", "BLOCKED CASES", "warning", "amber"],
  ["closed_cases", "CLOSED CASES", "task_alt", "green"],
];

const commentLimit = 200;

function CaseComments({ caseId, isOpen, disabled, profile }) {
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState("");
  const [feedback, setFeedback] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const submitInProgress = useRef(false);
  const comments = result?.data;
  const content = draft.trim();
  const length = Array.from(content).length;
  const canSubmit = isOpen && !disabled && comments && length > 0 && length <= commentLimit;

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    getCaseComments(caseId, { signal })
      .then((data) => { if (!signal.aborted) setResult({ data }); })
      .catch((error) => { if (!signal.aborted) setResult({ error: error.message }); });
    return () => controller.abort();
  }, [caseId, attempt]);

  async function submitComment(event) {
    event.preventDefault();
    if (!canSubmit || submitInProgress.current) return;
    submitInProgress.current = true;
    setSubmitting(true);
    setFeedback(null);
    try {
      const comment = await createCaseComment(caseId, content);
      setResult(({ data }) => ({ data: [...data, comment] }));
      setDraft("");
      setFeedback({ message: "Comment added." });
    } catch (error) {
      setFeedback({ error: error.message });
    } finally {
      submitInProgress.current = false;
      setSubmitting(false);
    }
  }

  return (
    <>
      <h3>Comments</h3>
      {!result && <p role="status">Loading comments…</p>}
      {result?.error && (
        <div className="cases-actions">
          <p role="alert">Could not load comments. {result.error}</p>
          <button type="button" className="cf-small-button" onClick={() => {
            setResult(null);
            setAttempt((previous) => previous + 1);
          }}>Retry comments</button>
        </div>
      )}
      {comments?.length === 0 && <p>No comments yet.</p>}
      {comments?.length > 0 && (
        <ul className="cases-task-list">
          {comments.map(({ id, author, content, created_at }) => (
            <li key={id}>
              {author === null ? "Unknown author" : author === profile?.id && profile.name
                ? profile.name : `User #${author}`}
              {" · "}
              <time dateTime={created_at}>{new Date(created_at).toLocaleString()}</time>
              <p className="cases-comment-content">{content}</p>
            </li>
          ))}
        </ul>
      )}
      {isOpen && comments && (
        <form onSubmit={submitComment}>
          <fieldset className="create-fields create-fieldset" disabled={disabled || submitting}>
            <label className="create-field create-full-width">Add a comment
              <textarea id={`case-comment-${caseId}`} name={`case-comment-${caseId}`}
                rows={3} required value={draft} aria-describedby={`comment-length-${caseId}`}
                onChange={(event) => setDraft(event.target.value)} />
            </label>
            <div className="create-full-width cases-actions">
              <button type="submit" className="cf-small-button primary" disabled={!canSubmit}>
                {submitting ? "Posting…" : "Post comment"}
              </button>
              <span id={`comment-length-${caseId}`}>
                {length > commentLimit ? "Comment must not exceed 200 characters." : `${length}/${commentLimit} characters`}
              </span>
            </div>
          </fieldset>
        </form>
      )}
      {feedback?.error && <p role="alert">{feedback.error}</p>}
      {feedback?.message && <p role="status">{feedback.message}</p>}
    </>
  );
}

export default function CasesList() {
  const [showNotifications, setShowNotifications] = useState(false);
  const [notificationStatus, setNotificationStatus] = useState("loading");
  const [notificationRetry, setNotificationRetry] = useState(0);
  const [readStatus, setReadStatus] = useState({});
  const notificationButton = useRef(null);

  const [profile, setProfile] = useState();
  const [cases, setCases] = useState(null);
  const [stats, setStats] = useState(null);
  const [departments, setDepartments] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [search, setSearch] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [selectedId, setSelectedId] = useState(null);
  const [details, setDetails] = useState(null);
  const [destination, setDestination] = useState("");
  const [staff, setStaff] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    getCases({ signal })
      .then((data) => { if (!signal.aborted) setCases({ data }); })
      .catch((error) => { if (!signal.aborted) setCases({ error: error.message }); });
    getCasesOverview({ signal })
      .then((data) => { if (!signal.aborted) setStats({ data }); })
      .catch((error) => { if (!signal.aborted) setStats({ error: error.message }); });
    getDepartments()
      .then((data) => {
        if (!Array.isArray(data)) throw new Error("Invalid department list.");
        if (!signal.aborted) setDepartments({ data });
      })
      .catch((error) => { if (!signal.aborted) setDepartments({ error: error.message }); });
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    if (selectedId === null) return;
    const controller = new AbortController();
    getCase(selectedId, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setDetails({ data, refresh }); })
      .catch((error) => { if (!controller.signal.aborted) setDetails({ error: error.message }); });
    return () => controller.abort();
  }, [selectedId, refresh]);

  useEffect(() => {
    if (!destination) return;
    let active = true;
    getAssignableStaff(destination)
      .then((data) => { if (active) setStaff({ data }); })
      .catch((error) => { if (active) setStaff({ error: error.message }); });
    return () => { active = false; };
  }, [destination]);

  const query = search.trim().toLowerCase();
  const matches = cases?.data?.filter((record) =>
    (`#${record.id}`.includes(query) || record.title.toLowerCase().includes(query)) &&
    (!departmentFilter || record.lead_department === Number(departmentFilter)) &&
    (!statusFilter || record.status === statusFilter)
  ) ?? [];
  const record = details?.data;
  const memberships = workflowMemberships(profile);
  const inLeadDepartment = memberships.some(({ department_id }) => department_id === record?.lead_department);
  const canManage = inLeadDepartment && record?.status === "open";
  const destinations = departments?.data?.filter(({ is_active, accepts_new_tasks }) =>
    is_active && accepts_new_tasks
  ) ?? [];
  const staffOptions = staff?.data ?? [];

  function selectDestination(id) {
    setDestination(id);
    setStaff(null);
  }

  function selectCase(id) {
    if (busy.current) return;
    setSelectedId(selectedId === id ? null : id);
    setDetails(null);
    setFeedback(null);
    selectDestination("");
  }

  function reload() {
    setDetails(null);
    selectDestination("");
    setRefresh((version) => version + 1);
  }

  async function save(action, message, confirmation, keepDetails = false) {
    if (busy.current || details?.refresh !== refresh || (confirmation && !window.confirm(confirmation))) return;
    busy.current = true;
    setSaving(true);
    setFeedback(null);
    try {
      await action();
      setFeedback({ message });
      if (keepDetails) setRefresh((version) => version + 1);
      else reload();
      return true;
    } catch (error) {
      setFeedback({ error: error.message });
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  function addTask(event) {
    event.preventDefault();
    if (!canManage || !staffOptions.length) return;
    const form = new FormData(event.currentTarget);
    const assignee = Number(form.get("current_assignee"));
    if (!staffOptions.some(({ user }) => user === assignee)) {
      setFeedback({ error: "Select an eligible staff member." });
      return;
    }
    save(() => createTask({ ...taskPayload(form), case: record.id }), "Task assigned.");
  }

  return (
    <div className="cf-dashboard cf-cases">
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
            retryNotifications={() => {
              setNotificationStatus("loading");
              setNotificationRetry((attempt) => attempt + 1);
            }}
            readStatus={readStatus}
            setReadStatus={setReadStatus}
          />
        </Topbar>

        <main className="cf-main cases-main">
          <section className="cf-stats cases-stats" aria-label="Case statistics">
            {cards.map(([field, label, icon, color]) => (
              <StatCard key={field} label={label} icon={icon} color={color}
                value={stats?.data?.[field] ?? "—"} warning={field === "blocked_cases"} />
            ))}
          </section>
          {!stats && <p role="status">Loading statistics…</p>}
          {stats?.error && <p role="alert">{stats.error}</p>}

          <header className="cases-heading">
            <h1>Cases &amp; Workflows</h1>
            {memberships.length > 0 && (
              <Link to="/cases/new" className="cf-button cf-button-primary">Create New Case</Link>
            )}
          </header>
          <section className="cases-filters cases-filter-grid" aria-label="Case filters">
            <input id="cases-search" name="cases-search" type="search" aria-label="Search by case ID or title" placeholder="Search by case ID or title…"
              value={search} onChange={(event) => setSearch(event.target.value)} />
            <select id="cases-department" name="cases-department" aria-label="Filter by lead department" value={departmentFilter}
              disabled={!departments?.data?.length} onChange={(event) => setDepartmentFilter(event.target.value)}>
              <option value="">All departments</option>
              {departments?.data?.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
            <select id="cases-status" name="cases-status" aria-label="Filter by status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="closed">Closed</option>
            </select>
          </section>

          {departments?.error && <p role="alert">Could not load departments. {departments.error}</p>}
          {(cases?.error || stats?.error || departments?.error) && (
            <div className="cases-actions">
              {cases?.error && <p role="alert">{cases.error}</p>}
              <button type="button" className="cf-small-button" disabled={saving} onClick={reload}>Retry overview</button>
            </div>
          )}
          {!cases && <p role="status">Loading cases…</p>}
          {cases?.data && !matches.length && <p role="status">
            {cases.data.length ? "No cases match these filters." : "No cases yet."}
          </p>}
          <Pagination key={`${search}:${departmentFilter}:${statusFilter}`} items={matches}>
            {(pageCases) => (
            <div className="cases-table-panel cases-table-scroll" tabIndex={0} role="region" aria-label="Case results">
              <table className="cases-table">
                <thead>
                  <tr>
                    {["Case ID & Title", "Lead Department", "Status", "Priority", "Details"].map((heading) => (
                      <th key={heading} scope="col">{heading}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pageCases.map((item) => {
                    const expanded = selectedId === item.id;
                    const leadDepartment = departments?.data?.find(({ id }) => id === item.lead_department)?.name ??
                      `Department #${item.lead_department}`;
                    return (
                      <Fragment key={item.id}>
                        <tr className={expanded ? "cases-selected" : undefined}>
                          <th scope="row">#{item.id} · {item.title}</th>
                          <td>{leadDepartment}</td>
                          <td>{item.status === "open" ? "Open" : "Closed"}</td>
                          <td>{priorities[item.priority]}</td>
                          <td>
                            <button type="button" className="cf-small-button" disabled={saving}
                              aria-expanded={expanded} aria-controls={expanded ? `case-details-${item.id}` : undefined}
                              aria-label={`${expanded ? "Hide" : "View"} details for case ${item.id}`}
                              onClick={() => selectCase(item.id)}>{expanded ? "Hide details" : "Details"}</button>
                          </td>
                        </tr>
                        {expanded && (
                          <tr>
                            <td colSpan={5}>
                              <section className="cases-detail" id={`case-details-${item.id}`} aria-labelledby={`case-heading-${item.id}`}>
                                <h2 id={`case-heading-${item.id}`}>
                                  {`Case #${item.id} · ${record?.title ?? item.title}`}
                                </h2>
                                {!details && <p role="status">Loading case details…</p>}
                                {details?.error && <div className="cases-actions">
                                  <p role="alert">{details.error}</p>
                                  <button type="button" className="cf-small-button" onClick={reload}>Retry details</button>
                                </div>}
                                {feedback?.error && <p role="alert">{feedback.error}</p>}
                                {feedback?.message && <p role="status">{feedback.message}</p>}
                                {saving && <p role="status">Saving…</p>}
                                {record && (
                                  <>
                                    <h3>Case information</h3>
                                    <p>Patient: {record.patient_full_name} · Status: {record.status === "open" ? "Open" : "Closed"}</p>
                                    <p>Lead department: {leadDepartment} · Priority: {priorities[record.priority]}</p>
                                    {canManage && (
                                      <EditCaseForm record={record} priorities={priorities} disabled={saving}
                                        onSave={(body) => save(() => updateCase(record.id, body), "Case updated.")} />
                                    )}
                                    <h3>Associated tasks</h3>
                                    {!record.tasks.length && <p>No tasks for this case.</p>}
                                    <ul className="cases-task-list">
                                      {record.tasks.map((task) => {
                                        const isOriginalAssigner = inLeadDepartment && task.original_assigner === profile?.id;
                                        const isCurrentAssignee = task.current_assignee === profile?.id &&
                                          memberships.some(({ department_id }) => department_id === task.assigned_department);
                                        const assignedDepartment = departments?.data?.find(({ id }) => id === task.assigned_department);
                                        const assigneeName = task.current_assignee === profile?.id
                                          ? profile.name
                                          : staffOptions.find(({ user }) => user === task.current_assignee)?.user_name;
                                        return (
                                          <li key={task.id}>
                                            {task.title} · {taskStatuses[task.status]}
                                            <p>
                                              Assignee: {assigneeName || `User #${task.current_assignee}`} · Department: {assignedDepartment?.name ?? `Department #${task.assigned_department}`}
                                              {task.due_at && ` · Due ${new Date(task.due_at).toLocaleString()}`}
                                            </p>
                                            <TaskBlockers task={task} caseStatus={record.status} canAct={isCurrentAssignee}
                                              disabled={saving || details.refresh !== refresh} refresh={refresh}
                                              onSave={(action, message) => save(action, message, undefined, true)}
                                              onCancel={isOriginalAssigner
                                                ? () => save(() => cancelTask(task.id), "Task cancelled.", "Cancel this task?")
                                                : undefined} />
                                            {isUnfinished(task) && (isOriginalAssigner || isCurrentAssignee) && (
                                              <ReassignTaskForm task={task} departments={destinations} disabled={saving}
                                                onSave={(body) => save(() => reassignTask(task.id, body), "Task reassigned.")} />
                                            )}
                                          </li>
                                        );
                                      })}
                                    </ul>
                                    <CaseComments key={record.id} caseId={record.id} isOpen={record.status === "open"}
                                      disabled={saving || details.refresh !== refresh} profile={profile} />
                                    {canManage && <h3>Case management</h3>}
                                    {canManage && !record.tasks.some(isUnfinished) && (
                                      <button type="button" className="cf-small-button" disabled={saving}
                                        onClick={() => save(() => closeCase(record.id), "Case closed.", "Close this case?")}>Close case</button>
                                    )}
                                    {canManage && (
                                      <details className="cases-add-task">
                                        <summary>Add task</summary>
                                        <form onSubmit={addTask}>
                                          <fieldset className="create-fields create-fieldset" disabled={saving}>
                                            <legend className="create-legend">Assign a task</legend>
                                            <label className="create-field">Task title
                                              <input name="task_title" required maxLength={200} />
                                            </label>
                                            <label className="create-field">Task department
                                              <select name="assigned_department" value={destination} required disabled={!destinations.length}
                                                onChange={(event) => selectDestination(event.target.value)}>
                                                <option value="" disabled>Select department</option>
                                                {destinations.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
                                              </select>
                                            </label>
                                            {departments?.data && !destinations.length && <p className="create-full-width" role="status">
                                              No departments are accepting tasks.
                                            </p>}
                                            <label className="create-field">Staff member
                                              <select key={destination} name="current_assignee" defaultValue="" required
                                                disabled={!staffOptions.length} aria-describedby={destination ? "staff-message" : undefined}>
                                                <option value="" disabled>{destination ? "Select staff member" : "Select a department first"}</option>
                                                {staffOptions.map(({ user, user_name, role_name }) => (
                                                  <option key={user} value={user}>{user_name} · {role_name}</option>
                                                ))}
                                              </select>
                                            </label>
                                            <label className="create-field">Deadline
                                              <input name="due_at" type="datetime-local" />
                                            </label>
                                            {destination && <p id="staff-message" className="create-full-width" role={staff?.error ? "alert" : "status"}>
                                              {staff?.error ? `Could not load staff. ${staff.error}` : !staff
                                                ? "Loading staff…" : !staffOptions.length ? "No eligible staff in this department." : ""}
                                            </p>}
                                            <label className="create-field create-full-width">Instructions
                                              <textarea name="description" rows={3} />
                                            </label>
                                            <div className="create-full-width">
                                              <button type="submit" className="cf-small-button primary" disabled={!staffOptions.length}>Assign task</button>
                                            </div>
                                          </fieldset>
                                        </form>
                                      </details>
                                    )}
                                  </>
                                )}
                              </section>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
            )}
          </Pagination>
        </main>
      </div>
    </div>
  );
}
