import { useEffect, useState, useRef } from "react";
import { Link } from "react-router-dom";
import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import Notifications from "../../components/common/Notifications";
import { localToday } from "../../components/cases/WorkflowForms";
import { getDepartments } from "../../api/auth";
import { createCase } from "../../api/cases";
import { getAssignableStaff, taskPayload, workflowMemberships } from "../../api/tasks";
import "../../styles/Dashboard.css";
import "../../styles/CreateCase.css";

function isCaseFormValid(form) {
  const requiredText = ["patient_full_name", "cni", "title", "task_title"];
  return form.elements.namedItem("date_of_birth").value <= localToday() && form.checkValidity() &&
    requiredText.every((name) => form.elements.namedItem(name).value.trim() !== "");
}

export default function CreateCase() {
  const [showNotifications, setShowNotifications] = useState(false);
  const [notificationStatus, setNotificationStatus] = useState("loading");
  const [notificationRetry, setNotificationRetry] = useState(0);
  const [readStatus, setReadStatus] = useState({});
  const notificationButton = useRef(null);
  const [profile, setProfile] = useState();
  const [taskDepartments, setTaskDepartments] = useState();
  const [departmentId, setDepartmentId] = useState("");
  const [staff, setStaff] = useState(null);
  const [staffError, setStaffError] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState(null);
  const [formValid, setFormValid] = useState(false);
  const submitting = useRef(false);

  useEffect(() => {
    let active = true;

    async function loadTaskDepartments() {
      try {
        const departments = await getDepartments();
        if (!Array.isArray(departments)) throw new Error("Invalid department list.");
        if (active) setTaskDepartments(departments);
      } catch {
        if (active) setTaskDepartments(null);
      }
    }

    loadTaskDepartments();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!departmentId) return;
    let active = true;
    getAssignableStaff(departmentId)
      .then((members) => { if (active) setStaff(members); })
      .catch((error) => { if (active) setStaffError(error.message); });
    return () => { active = false; };
  }, [departmentId]);

  const leadDepartments = workflowMemberships(profile);
  const destinations = taskDepartments?.filter((department) =>
    department.is_active && department.accepts_new_tasks
  ) ?? [];

  async function submitCase(event) {
    event.preventDefault();
    if (submitting.current || created || !leadDepartments.length || !staff?.length ||
        !isCaseFormValid(event.currentTarget)) return;
    const form = new FormData(event.currentTarget);
    if (!staff.some((member) => String(member.user) === form.get("current_assignee"))) return;
    submitting.current = true;
    setSaving(true);
    setError("");
    try {
      const record = await createCase({
        patient_full_name: form.get("patient_full_name").trim(),
        cni: form.get("cni").trim(),
        date_of_birth: form.get("date_of_birth"),
        gender: form.get("gender"),
        title: form.get("title").trim(),
        priority: form.get("priority"),
        lead_department: Number(form.get("lead_department")),
        first_task: taskPayload(form),
      });
      setCreated(record);
    } catch (error) {
      setError(error.message);
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  function retryNotifications() {
    setNotificationStatus("loading");
    setNotificationRetry((attempt) => attempt + 1);
  }

  return (
    <div className="cf-dashboard cf-create-case">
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

        <main className="cf-main create-main">
          <header className="create-header">
            <nav className="create-breadcrumb">
              <Link to="/cases">
                <span className="material-symbols-outlined">
                  folder_managed
                </span>
                Cases
              </Link>
              <span>/</span>
              <span>Create New Case</span>
            </nav>

            <h1>Initiate Operational Case</h1>

            <div className="create-header-bottom">
              <p>
                Create a new case manually by entering the initial
                information and assigning the first task.
              </p>
            </div>
          </header>

          <form
            className="create-layout"
            onChange={(event) => setFormValid(isCaseFormValid(event.currentTarget))}
            onSubmit={submitCase}
          >
            <section className="create-section">
              <div className="create-section-heading">
                <h2>
                  <span className="create-number">1</span>
                  Case Information
                </h2>
              </div>

              <p className="create-description">
                Enter the patient and case details.
              </p>

              <fieldset className="create-fields create-fieldset" disabled={saving || Boolean(created)}>
                <legend className="create-legend">Patient and case information</legend>
                <label className="create-field">Patient Full Name
                  <input id="create-patient-full-name" name="patient_full_name" maxLength={200} required />
                </label>
                <label className="create-field">CNI
                  <input id="create-cni" name="cni" maxLength={30} required />
                </label>
                <label className="create-field">Date of Birth
                  <input id="create-date-of-birth" name="date_of_birth" type="date" max={localToday()} required />
                </label>
                <label className="create-field">Gender
                  <select id="create-gender" name="gender" defaultValue="" required>
                    <option value="" disabled>Select gender</option>
                    <option value="male">Male</option>
                    <option value="female">Female</option>
                  </select>
                </label>
                <label className="create-field">Case Title
                  <input id="create-title" name="title" maxLength={200} required />
                </label>
                <label className="create-field">Priority
                  <select id="create-priority" name="priority" defaultValue="medium">
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="urgent">Urgent</option>
                  </select>
                </label>
                <label className="create-field">Lead Department
                  <select id="create-lead-department" name="lead_department" defaultValue="" required>
                    <option value="" disabled>Select lead department</option>
                    {leadDepartments.map((membership) => (
                      <option key={membership.department_id} value={membership.department_id}>
                        {membership.department_name}
                      </option>
                    ))}
                  </select>
                </label>
              </fieldset>
              {!leadDepartments.length && (
                <p role="status">{profile === undefined ? "Loading your workflow permissions…" : profile
                  ? "Case creation requires a workflow membership in an active lead department."
                  : "Your workflow permissions are unavailable."}</p>
              )}
            </section>

            <section className="create-section">
              <div className="create-section-heading">
                <h2>
                  <span className="create-number">2</span>
                  Create First Task
                </h2>
              </div>

              <p className="create-description">
                Assign the first task to the appropriate staff member.
                Additional tasks can be added later.
              </p>

              <fieldset className="create-fields create-fieldset" disabled={saving || Boolean(created)}>
                <legend className="create-legend">First task information</legend>
                <label className="create-field">Task Title
                  <input id="create-task-title" name="task_title" maxLength={200} required />
                </label>
                <label className="create-field">Task Department
                  <select id="create-assigned-department" name="assigned_department" value={departmentId} disabled={!destinations.length}
                    required onChange={(event) => {
                      if (event.target.value === departmentId) return;
                      setDepartmentId(event.target.value);
                      setStaff(null);
                      setStaffError("");
                      setFormValid(false);
                    }}>
                    <option value="" disabled>Select task department</option>
                    {destinations.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
                  </select>
                </label>
                {!destinations.length && <p role="status" className="create-full-width">
                  {taskDepartments === undefined ? "Loading departments…" : taskDepartments === null
                    ? "Departments unavailable." : "No departments are accepting tasks."}
                </p>}
                <label className="create-field">Staff Member
                  <select key={departmentId} id="create-current-assignee" name="current_assignee" defaultValue=""
                    disabled={!staff?.length} aria-describedby={departmentId ? "first-task-staff-status" : undefined}
                    required>
                    <option value="" disabled>{departmentId ? "Select staff member" : "Select a department first"}</option>
                    {staff?.map((member) => (
                      <option key={member.user} value={member.user}>{member.user_name} · {member.role_name}</option>
                    ))}
                  </select>
                </label>
                <label className="create-field">Deadline
                  <input id="create-due-at" name="due_at" type="datetime-local" />
                </label>
                {departmentId && <p id="first-task-staff-status" className="create-full-width"
                  role={staffError ? "alert" : "status"}>
                  {staffError ? `Could not load staff. ${staffError}` : staff === null
                    ? "Loading staff…" : staff.length ? "" : "No eligible staff in this department."}
                </p>}
                <label className="create-field create-full-width">Instructions
                  <textarea id="create-description" name="description" rows={3} />
                </label>
              </fieldset>
            </section>

            {error && <p role="alert">{error}</p>}
            {created && <p role="status">Case #{created.id} and its first task were created.</p>}

            <div className="create-actions">
              <Link className="create-cancel" to="/cases">
                {created ? "Back to Cases" : "Cancel"}
              </Link>

              <button
                className="create-submit"
                type="submit"
                disabled={saving || Boolean(created) || !leadDepartments.length || !staff?.length || !formValid}
              >
                {saving ? "Creating case…" : "Create Case"}
                <span className="material-symbols-outlined">
                  arrow_forward
                </span>
              </button>
            </div>
          </form>
        </main>
      </div>
    </div>
  );
}
