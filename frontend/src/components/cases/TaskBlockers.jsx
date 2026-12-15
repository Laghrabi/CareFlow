import { useEffect, useState } from "react";
import { getTaskBlockers, isUnfinished, reportBlocker, resolveBlocker } from "../../api/tasks";
import { WorkflowForm } from "./WorkflowForms";

export default function TaskBlockers({ task, caseStatus, canAct, disabled, refresh, onSave, onCancel }) {
  const [expanded, setExpanded] = useState(false);
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const mayCancel = Boolean(onCancel) && isUnfinished(task) && task.status !== "blocked";
  const shouldLoad = expanded || mayCancel;

  useEffect(() => {
    if (!shouldLoad) return;
    const controller = new AbortController();
    const { signal } = controller;
    getTaskBlockers(task.id, { signal })
      .then((data) => { if (!signal.aborted) setResult({ data, refresh, attempt }); })
      .catch((error) => { if (!signal.aborted) setResult({ error: error.message, refresh, attempt }); });
    return () => controller.abort();
  }, [task.id, refresh, attempt, shouldLoad]);

  const current = result?.refresh === refresh && result.attempt === attempt ? result : null;
  const blockers = current?.data;
  const caseAllowsActions = caseStatus === undefined || caseStatus === "open";

  function report(form) {
    return onSave(() => reportBlocker(task.id, {
      reason: form.get("reason").trim(),
      description: form.get("description").trim(),
    }), "Blocker reported.");
  }

  return (
    <>
      {mayCancel && blockers && blockers.every((blocker) => blocker.status !== "open") && (
        <button type="button" className="cf-small-button" disabled={disabled}
          aria-label={`Cancel task: ${task.title}`} onClick={onCancel}>
          Cancel task
        </button>
      )}
      <details className="cases-add-task" onToggle={(event) => setExpanded(event.currentTarget.open)}>
        <summary>Blockers</summary>
        {expanded && (
          <>
            {!current && <p role="status">Loading blockers…</p>}
            {current?.error && (
              <div>
                <p role="alert">{current.error}</p>
                <button type="button" className="cf-small-button" onClick={() => setAttempt(attempt + 1)}>
                  Retry blockers
                </button>
              </div>
            )}
            {blockers?.length === 0 && <p>No blockers reported.</p>}
            {blockers?.map((blocker) => (
              <details key={blocker.id}>
                <summary>{blocker.reason} · {blocker.status === "open" ? "Open" : "Resolved"}</summary>
                {blocker.description && <p>{blocker.description}</p>}
                <p>Reported by user #{blocker.reported_by} · {new Date(blocker.reported_at).toLocaleString()}</p>
                {blocker.status === "resolved" && (
                  <p>Resolved{blocker.resolved_by !== null && ` by user #${blocker.resolved_by}`}
                    {blocker.resolved_at && ` · ${new Date(blocker.resolved_at).toLocaleString()}`}</p>
                )}
                {caseAllowsActions && canAct && blocker.can_resolve && (
                  <button type="button" className="cf-small-button" disabled={disabled}
                    onClick={() => onSave(() => resolveBlocker(blocker.id), "Blocker resolved.")}>
                    Resolve blocker
                  </button>
                )}
              </details>
            ))}
            {caseAllowsActions && canAct && isUnfinished(task) && (
              <WorkflowForm label="Report blocker" subject={task.title} disabled={disabled} onSave={report}>
                <label className="create-field create-full-width">Reason
                  <input name="reason" maxLength={200} required />
                </label>
                <label className="create-field create-full-width">Description
                  <textarea name="description" rows={3} />
                </label>
              </WorkflowForm>
            )}
          </>
        )}
      </details>
    </>
  );
}
