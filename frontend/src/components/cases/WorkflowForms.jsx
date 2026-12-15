import { useEffect, useId, useRef, useState } from "react";
import { getAssignableStaff } from "../../api/tasks";
import "../../styles/CreateCase.css";

function isFormValid(form) {
  const deadline = form.elements.namedItem("due_at")?.value;
  return (!deadline || Number.isFinite(Date.parse(deadline))) && form.checkValidity() &&
    Array.from(form.querySelectorAll("[required]")).every((field) => field.value.trim() !== "");
}

export function WorkflowForm({ label, subject, disabled, onSave, children }) {
  const [open, setOpen] = useState(false);
  const [valid, setValid] = useState(false);
  const formId = useId();
  const formRef = useRef(null);

  useEffect(() => {
    if (open) setValid(isFormValid(formRef.current));
  }, [open]);

  async function submit(event) {
    event.preventDefault();
    if (disabled || !isFormValid(event.currentTarget)) return;
    if (await onSave(new FormData(event.currentTarget))) setOpen(false);
  }

  return (
    <div className="cases-add-task">
      <button type="button" className="cf-small-button" disabled={disabled}
        aria-label={`${label}: ${subject}`} aria-expanded={open}
        aria-controls={open ? formId : undefined} onClick={() => setOpen(!open)}>
        {label}
      </button>
      {open && (
        <form id={formId} ref={formRef} onSubmit={submit}
          onChange={(event) => setValid(
            event.target.name !== "assigned_department" && isFormValid(event.currentTarget)
          )}>
          <fieldset className="create-fields create-fieldset" disabled={disabled}>
            <legend className="create-legend">{label}</legend>
            {children}
            <div className="create-full-width">
              <button type="submit" className="cf-small-button" disabled={disabled || !valid}>Save changes</button>
            </div>
          </fieldset>
        </form>
      )}
    </div>
  );
}

export function EditCaseForm({ record, priorities, disabled, onSave }) {
  function save(form) {
    return onSave({
      patient_full_name: form.get("patient_full_name").trim(),
      date_of_birth: form.get("date_of_birth"),
      cni: form.get("cni").trim(),
      gender: form.get("gender"),
      title: form.get("title").trim(),
      priority: form.get("priority"),
      initial_note: form.get("initial_note").trim(),
    });
  }

  return (
    <WorkflowForm label="Edit Case" subject={record.title} disabled={disabled} onSave={save}>
      <label className="create-field">Patient full name
        <input name="patient_full_name" defaultValue={record.patient_full_name} maxLength={200} required />
      </label>
      <label className="create-field">Date of birth
        <input name="date_of_birth" type="date" defaultValue={record.date_of_birth} required />
      </label>
      <label className="create-field">CNI
        <input name="cni" defaultValue={record.cni} maxLength={30} required />
      </label>
      <label className="create-field">Gender
        <select name="gender" defaultValue={record.gender} required>
          <option value="male">Male</option>
          <option value="female">Female</option>
        </select>
      </label>
      <label className="create-field">Case title
        <input name="title" defaultValue={record.title} maxLength={200} required />
      </label>
      <label className="create-field">Priority
        <select name="priority" defaultValue={record.priority}>
          {Object.entries(priorities).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label className="create-field create-full-width">Initial note
        <textarea name="initial_note" defaultValue={record.initial_note} rows={3} />
      </label>
    </WorkflowForm>
  );
}

export function EditTaskForm({ task, disabled, onSave }) {
  let deadline = "";
  if (task.due_at) {
    const date = new Date(task.due_at);
    const localTime = date.getTime() - date.getTimezoneOffset() * 60_000;
    deadline = new Date(localTime).toISOString().slice(0, 16);
  }

  function save(form) {
    const value = form.get("due_at");
    const dueAt = value === deadline ? task.due_at : value ? new Date(value).toISOString() : null;
    return onSave({
      title: form.get("title").trim(),
      description: form.get("description").trim(),
      due_at: dueAt,
    });
  }

  return (
    <WorkflowForm label="Edit Task" subject={task.title} disabled={disabled} onSave={save}>
      <label className="create-field">Task title
        <input name="title" defaultValue={task.title} maxLength={200} required />
      </label>
      <label className="create-field">Deadline
        <input name="due_at" type="datetime-local" defaultValue={deadline} />
      </label>
      <label className="create-field create-full-width">Instructions
        <textarea name="description" defaultValue={task.description} rows={3} />
      </label>
    </WorkflowForm>
  );
}

function ReassignFields({ departments, currentAssignee }) {
  const [destination, setDestination] = useState("");
  const [staff, setStaff] = useState(null);
  const destinations = departments.filter(({ is_active, accepts_new_tasks }) => is_active && accepts_new_tasks);
  const options = staff?.data ?? [];

  useEffect(() => {
    if (!destination) return;
    let active = true;
    getAssignableStaff(destination)
      .then((members) => {
        if (active) setStaff({ data: members.filter(({ user }) => user !== currentAssignee) });
      })
      .catch((error) => { if (active) setStaff({ error: error.message }); });
    return () => { active = false; };
  }, [destination, currentAssignee]);

  return (
    <>
      <label className="create-field">Task department
        <select name="assigned_department" value={destination} required disabled={!destinations.length}
          onChange={(event) => {
            setDestination(event.target.value);
            setStaff(null);
          }}>
          <option value="" disabled>Select department</option>
          {destinations.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <label className="create-field">New staff member
        <select key={destination} name="current_assignee" defaultValue="" required disabled={!options.length}>
          <option value="" disabled>{destination ? "Select staff member" : "Select a department first"}</option>
          {options.map(({ user, user_name, role_name }) => (
            <option key={user} value={user}>{user_name} · {role_name}</option>
          ))}
        </select>
      </label>
      {!destinations.length && <p className="create-full-width" role="status">No task departments available.</p>}
      {destination && staff?.error && <p className="create-full-width" role="alert">Could not load staff. {staff.error}</p>}
      {destination && !staff?.error && !options.length && <p className="create-full-width" role="status">
        {staff ? "No other eligible staff in this department." : "Loading staff…"}
      </p>}
    </>
  );
}

export function ReassignTaskForm({ task, departments, disabled, onSave }) {
  function save(form) {
    const currentAssignee = Number(form.get("current_assignee"));
    const department = Number(form.get("assigned_department"));
    if (currentAssignee === task.current_assignee || !currentAssignee ||
        !departments.some(({ id, is_active, accepts_new_tasks }) =>
          id === department && is_active && accepts_new_tasks
        )) return;

    return onSave({ current_assignee: currentAssignee, assigned_department: department });
  }

  return (
    <WorkflowForm key={task.current_assignee} label="Reassign Task" subject={task.title}
      disabled={disabled} onSave={save}>
      <ReassignFields departments={departments} currentAssignee={task.current_assignee} />
    </WorkflowForm>
  );
}
