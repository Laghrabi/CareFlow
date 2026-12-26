import { useEffect, useRef, useState } from "react";
import { editStaff } from "../../api/users";
import "../../styles/StaffActivityModal.css";

/** Trim the address and lowercase its domain while preserving the local part. */
function normalizeEmail(email) {
    const trimmed = email.trim();
    const domainStart = trimmed.lastIndexOf("@") + 1;
    return domainStart
        ? trimmed.slice(0, domainStart) + trimmed.slice(domainStart).toLowerCase()
        : trimmed;
}

/**
 * Edit the supplied staff member's name and email.
 * Require a valid, meaningful change before submitting and notify the parent on success.
 */
export default function EditUserModal({ staff, onClose, onSuccess }) {
    const [name, setName] = useState(staff.name);
    const [email, setEmail] = useState(staff.email);
    const [error, setError] = useState("");
    const [saving, setSaving] = useState(false);
    const [validEmail, setValidEmail] = useState(true);
    const emailInput = useRef(null);
    const dialog = useRef(null);
    const busy = useRef(false);
    const hasChanges = name.trim() !== staff.name.trim() ||
        normalizeEmail(email) !== normalizeEmail(staff.email);
    const canSave = hasChanges && Boolean(name.trim()) && validEmail && !saving;

    useEffect(() => {
        const element = dialog.current;
        element.showModal();
        setValidEmail(emailInput.current.validity.valid);
        return () => element.close();
    }, []);

    function close() {
        if (!busy.current) {
            dialog.current.close();
            onClose();
        }
    }

    /** Submit changed identity fields once and leave the form open on failure. */
    async function save(event) {
        event.preventDefault();
        if (busy.current || !canSave || !event.currentTarget.checkValidity()) {
            return;
        }

        busy.current = true;
        setSaving(true);
        setError("");
        try {
            await editStaff(staff.id, { name: name.trim(), email: email.trim() });
        } catch (err) {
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
            aria-labelledby="edit-user-title"
            onCancel={(event) => { event.preventDefault(); close(); }}
        >
            <form className="staff-activity-content" onSubmit={save} aria-busy={saving}>
                <header className="staff-activity-header">
                    <h2 id="edit-user-title">Edit User</h2>
                    <button type="button" className="staff-activity-close"
                        aria-label="Close edit user" onClick={close} disabled={saving}>
                        <span className="material-symbols-outlined" aria-hidden="true">close</span>
                    </button>
                </header>
                <div className="staff-activity-body users-edit-fields">
                    <label>
                        Name
                        <input value={name} onChange={(event) => setName(event.target.value)}
                            maxLength={100} required disabled={saving} />
                    </label>
                    <label>
                        Email
                        <input ref={emailInput} type="email" value={email} onChange={(event) => {
                            setEmail(event.target.value);
                            setValidEmail(event.target.validity.valid);
                        }}
                            maxLength={255} required disabled={saving} />
                    </label>
                    {error && <p className="staff-activity-error" role="alert">{error}</p>}
                </div>
                <footer className="staff-activity-footer">
                    <button type="button" className="staff-activity-cancel"
                        onClick={close} disabled={saving}>Cancel</button>
                    <button type="submit" className="staff-activity-confirm staff-activity-confirm-success"
                        disabled={!canSave}>{saving ? "Saving…" : "Save Changes"}</button>
                </footer>
            </form>
        </dialog>
    );
}
