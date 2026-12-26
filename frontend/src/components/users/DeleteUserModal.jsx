import { useEffect, useRef, useState } from "react";
import { deleteStaff, getStaffDeletionEligibility } from "../../api/users";
import "../../styles/StaffActivityModal.css";

/**
 * Confirm permanent deletion for the supplied staff member.
 * Fetch backend eligibility before enabling confirmation and notify the parent after deletion.
 */
export default function DeleteUserModal({ staff, onClose, onSuccess }) {
    const [eligibility, setEligibility] = useState(null);
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState("");
    const [attempt, setAttempt] = useState(0);
    const dialog = useRef(null);
    const busy = useRef(false);

    useEffect(() => {
        const element = dialog.current;
        element.showModal();
        return () => element.close();
    }, []);

    useEffect(() => {
        const controller = new AbortController();
        getStaffDeletionEligibility(staff.id, controller.signal)
            .then((result) => {
                if (!controller.signal.aborted) setEligibility(result);
            })
            .catch((err) => {
                if (!controller.signal.aborted) setError(err.message);
            })
            .finally(() => {
                if (!controller.signal.aborted) setLoading(false);
            });
        return () => controller.abort();
    }, [staff.id, attempt]);

    /** Clear stale eligibility and request a fresh deletion check. */
    function retry() {
        setEligibility(null);
        setError("");
        setLoading(true);
        setAttempt((previous) => previous + 1);
    }

    function close() {
        if (!busy.current) {
            dialog.current.close();
            onClose();
        }
    }

    /**
     * Request deletion after an eligible response and prevent duplicate submissions.
     * Clear eligibility after a failure so another attempt requires a fresh check.
     */
    async function confirm(event) {
        event.preventDefault();
        if (busy.current || loading || eligibility?.eligible !== true) return;

        busy.current = true;
        setSaving(true);
        setError("");
        try {
            await deleteStaff(staff.id);
        } catch (err) {
            setEligibility(null);
            setError(err.message);
            return;
        } finally {
            busy.current = false;
            setSaving(false);
        }
        dialog.current.close();
        onSuccess();
    }

    return (
        <dialog
            ref={dialog}
            className="staff-activity-modal"
            aria-labelledby="delete-user-title"
            onCancel={(event) => { event.preventDefault(); close(); }}
        >
            <form className="staff-activity-content" onSubmit={confirm} aria-busy={loading || saving}>
                <header className="staff-activity-header">
                    <h2 id="delete-user-title">Delete User</h2>
                    <button type="button" className="staff-activity-close"
                        aria-label="Close delete user" onClick={close} disabled={saving}>
                        <span className="material-symbols-outlined" aria-hidden="true">close</span>
                    </button>
                </header>
                <div className="staff-activity-body">
                    <p><strong>{staff.name}</strong> ({staff.email})</p>
                    <p>Deleting this account is permanent.</p>
                    {loading && <p role="status">Checking deletion eligibility…</p>}
                    {eligibility?.eligible === false && (
                        <p className="staff-activity-error" role="alert">{eligibility.message}</p>
                    )}
                    {error && <p className="staff-activity-error" role="alert">{error}</p>}
                    {!loading && !saving && eligibility?.eligible !== true && (
                        <button type="button" className="staff-activity-cancel" onClick={retry}>
                            Check again
                        </button>
                    )}
                </div>
                <footer className="staff-activity-footer">
                    <button type="button" className="staff-activity-cancel"
                        onClick={close} disabled={saving}>Cancel</button>
                    <button type="submit" className="staff-activity-confirm staff-activity-confirm-danger"
                        disabled={loading || saving || eligibility?.eligible !== true}>
                        {saving ? "Deleting…" : "Delete User"}
                    </button>
                </footer>
            </form>
        </dialog>
    );
}
