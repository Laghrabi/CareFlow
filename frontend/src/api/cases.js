import { isTask, workflowRequest } from "./tasks.js";

function isCase(record) {
  return Number.isInteger(record?.id) &&
    typeof record.title === "string" &&
    typeof record.patient_full_name === "string" &&
    Number.isInteger(record.lead_department) &&
    ["open", "closed"].includes(record.status) &&
    ["low", "medium", "high", "urgent"].includes(record.priority);
}

export async function getCases({ signal } = {}) {
  const records = await workflowRequest("/api/cases/", { signal });
  if (!Array.isArray(records) || !records.every(isCase)) {
    throw new Error("The server returned an invalid case list.");
  }
  return records;
}

async function caseDetail(url, options, id) {
  const record = await workflowRequest(url, options);
  if (!isCase(record) || (id !== undefined && record.id !== id) ||
      typeof record.date_of_birth !== "string" || typeof record.cni !== "string" ||
      typeof record.initial_note !== "string" || !["male", "female"].includes(record.gender) ||
      !Array.isArray(record.tasks) || !record.tasks.every((task) => isTask(task) && task.case === record.id)) {
    throw new Error(options.method
      ? "Could not verify the saved case. Check Cases before trying again."
      : "The server returned invalid case details.");
  }
  return record;
}

export function getCase(id, { signal } = {}) {
  return caseDetail(`/api/cases/${id}/`, { signal }, id);
}

export function createCase(body) {
  return caseDetail("/api/cases/", { method: "POST", body });
}

export function updateCase(id, body) {
  return caseDetail(`/api/cases/${id}/`, { method: "PATCH", body }, id);
}

export function closeCase(id) {
  return caseDetail(`/api/cases/${id}/close/`, { method: "POST" }, id);
}

function isCaseComment(comment, caseId) {
  return Number.isInteger(comment?.id) && comment.case === caseId &&
    (comment.author === null || Number.isInteger(comment.author)) &&
    typeof comment.content === "string" && Number.isFinite(Date.parse(comment.created_at));
}

export async function getCaseComments(id, { signal } = {}) {
  const data = await workflowRequest(`/api/cases/${id}/comments/`, { signal });
  if (!Array.isArray(data?.comments) || !data.comments.every((comment) => isCaseComment(comment, id))) {
    throw new Error("The server returned an invalid comment list.");
  }
  return data.comments;
}

export async function createCaseComment(id, content) {
  const comment = await workflowRequest(`/api/cases/${id}/comments/`, {
    method: "POST",
    body: { content },
  });
  if (!isCaseComment(comment, id)) {
    throw new Error("Could not verify the saved comment. Check the comments before trying again.");
  }
  return comment;
}
