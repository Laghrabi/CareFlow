import { getCsrfToken, getDepartmentMemberships } from "./auth.js";

function errorMessage(value, field = "") {
  if (typeof value === "string") return field ? `${field}: ${value}` : value;
  if (Array.isArray(value)) return value.map((item) => errorMessage(item, field)).join(" ");
  if (!value || typeof value !== "object") return "";
  return Object.entries(value).map(([key, item]) =>
    errorMessage(item, field ? `${field}.${key}` : key)
  ).filter(Boolean).join(" ");
}

export async function workflowRequest(url, { signal, method = "GET", body } = {}) {
  const options = { method, credentials: "include", signal };
  if (method !== "GET") {
    options.headers = { "X-CSRFToken": await getCsrfToken() };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
  }

  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new Error(method === "GET"
      ? "Unable to reach the workflow service."
      : "The connection was interrupted. Check whether the change was saved before trying again.");
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 || data?.detail === "Authentication credentials were not provided.") {
      throw new Error("Sign in to continue.");
    }
    if (response.status >= 500) {
      throw new Error(method === "GET"
        ? "The workflow service is unavailable."
        : "The workflow service returned an error. Check whether the change was saved before trying again.");
    }
    throw new Error(data?.detail || errorMessage(data) || `Workflow request failed (${response.status}).`);
  }
  return data;
}

const workflowRoles = ["Doctor", "Nurse", "Administrator"];

export const taskStatuses = {
  assigned: "Assigned",
  in_progress: "In progress",
  blocked: "Blocked",
  completed: "Completed",
  cancelled: "Cancelled",
};

export function isUnfinished(task) {
  return ["assigned", "in_progress", "blocked"].includes(task.status);
}

export function workflowMemberships(profile) {
  if (!profile?.is_active) return [];
  return profile.department_memberships?.filter((membership) =>
    membership.department_is_active && workflowRoles.includes(membership.role_name)
  ) ?? [];
}

export async function getAssignableStaff(departmentId) {
  const members = await getDepartmentMemberships(departmentId);
  if (!Array.isArray(members) || !members.every((member) =>
    Number.isInteger(member?.user) && member.department === Number(departmentId) &&
    typeof member.is_active === "boolean" && typeof member.role_name === "string" &&
    typeof member.user_name === "string"
  )) {
    throw new Error("The server returned an invalid staff list.");
  }
  return members.filter((member) => member.is_active && workflowRoles.includes(member.role_name));
}

export function taskPayload(form) {
  const deadline = form.get("due_at");
  const title = form.get("task_title").trim();
  if (!title) throw new Error("Enter a task title.");
  return {
    title,
    description: form.get("description").trim(),
    assigned_department: Number(form.get("assigned_department")),
    current_assignee: Number(form.get("current_assignee")),
    due_at: deadline ? new Date(deadline).toISOString() : null,
  };
}

export function isTask(task) {
  return Number.isInteger(task?.id) &&
    typeof task.title === "string" &&
    typeof task.description === "string" &&
    ["assigned", "in_progress", "blocked", "completed", "cancelled"].includes(task.status) &&
    Number.isInteger(task.case) &&
    Number.isInteger(task.assigned_department) &&
    Number.isInteger(task.original_assigner) &&
    Number.isInteger(task.current_assignee) &&
    typeof task.is_overdue === "boolean" &&
    (task.due_at === null || (typeof task.due_at === "string" && Number.isFinite(Date.parse(task.due_at))));
}

export async function getTasks({ signal } = {}) {
  const tasks = await workflowRequest("/api/tasks/", { signal });
  if (!Array.isArray(tasks) || !tasks.every(isTask)) {
    throw new Error("The server returned an invalid task list.");
  }
  return tasks;
}

async function saveTask(url, method, body, id) {
  const task = await workflowRequest(url, { method, body });
  if (!isTask(task) || (id !== undefined && task.id !== id)) {
    throw new Error("Could not verify the saved task. Refresh before trying again.");
  }
  return task;
}

export function createTask(body) {
  return saveTask("/api/tasks/", "POST", body);
}

export function updateTask(id, body) {
  return saveTask(`/api/tasks/${id}/`, "PATCH", body, id);
}

export function reassignTask(id, body) {
  return saveTask(`/api/tasks/${id}/reassign/`, "POST", body, id);
}

export function startTask(id) {
  return saveTask(`/api/tasks/${id}/start/`, "POST", undefined, id);
}

export function completeTask(id) {
  return saveTask(`/api/tasks/${id}/complete/`, "POST", undefined, id);
}

export function cancelTask(id) {
  return saveTask(`/api/tasks/${id}/cancel/`, "POST", undefined, id);
}

function isBlocker(blocker) {
  return Number.isInteger(blocker?.id) &&
    Number.isInteger(blocker.task) &&
    typeof blocker.reason === "string" &&
    typeof blocker.description === "string" &&
    ["open", "resolved"].includes(blocker.status) &&
    Number.isInteger(blocker.reported_by) &&
    typeof blocker.reported_at === "string" &&
    (blocker.resolved_by === null || Number.isInteger(blocker.resolved_by)) &&
    (blocker.resolved_at === null || typeof blocker.resolved_at === "string") &&
    typeof blocker.can_resolve === "boolean";
}

export async function getTaskBlockers(taskId, { signal } = {}) {
  const blockers = await workflowRequest(`/api/tasks/${taskId}/blockers/`, { signal });
  if (!Array.isArray(blockers) || !blockers.every((blocker) => isBlocker(blocker) && blocker.task === taskId)) {
    throw new Error("The server returned an invalid blocker list.");
  }
  return blockers;
}

export async function getBlocker(id, { signal } = {}) {
  const blocker = await workflowRequest(`/api/blockers/${id}/`, { signal });
  if (!isBlocker(blocker) || blocker.id !== id) {
    throw new Error("The server returned invalid blocker details.");
  }
  return blocker;
}

export async function reportBlocker(taskId, body) {
  const blocker = await workflowRequest(`/api/tasks/${taskId}/blockers/`, { method: "POST", body });
  if (!isBlocker(blocker) || blocker.task !== taskId || blocker.status !== "open") {
    throw new Error("Could not verify the reported blocker. Refresh before trying again.");
  }
  return blocker;
}

export async function resolveBlocker(id) {
  const blocker = await workflowRequest(`/api/blockers/${id}/resolve/`, { method: "POST" });
  if (!isBlocker(blocker) || blocker.id !== id || blocker.status !== "resolved") {
    throw new Error("Could not verify the resolved blocker. Refresh before trying again.");
  }
  return blocker;
}
