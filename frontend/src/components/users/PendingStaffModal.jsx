import { useState, useEffect, useRef } from "react";

import {
    approveRegistration,
    rejectRegistration,
} from "../../api/users";

import "../../styles/PendingStaffModal.css";

/**
 * Display pending registrations with loading, error, and retry states supplied by the parent.
 * Confirm approval or rejection and notify the parent when the request succeeds.
 */
function PendingStaffModal({
    pendingStaff,
    loading,
    error,
    onClose,
    onRetry,
    onSuccess,
    getInitials,
}) {

    const [registrationAction, setRegistrationAction] = useState(null);
    const [submitting, setSubmitting] = useState(false);
    const [actionError, setActionError] = useState(null);
    const [actionSuccess, setActionSuccess] = useState("");

    const dialogRef = useRef(null);

    useEffect(() => {
        const dialog = dialogRef.current;

        dialog.showModal();

        return () => {
            dialog.close();
        };
    }, []);

    const submittingRef = useRef(false);

    function closeModal() {
         if (submittingRef.current) {
            return;
        }

        dialogRef.current.close();
        onClose();
    }

    function handleOverlayClick(event) {
        if (event.target === event.currentTarget) {
            closeModal();
        }
    }

    function handleCancel(event) {
        event.preventDefault();
        closeModal();
    }

    /** Select the registration and action to confirm, clearing the previous result. */
    function selectRegistrationAction(staffId, action) {
        if (submittingRef.current || loading || error) {
            return;
        }

        setActionError(null);
        setActionSuccess("");

        setRegistrationAction({
            staffId: staffId,
            action: action,
        });
    }

    function cancelRegistrationAction() {
        if (submittingRef.current) {
            return;
        }

        setRegistrationAction(null);
    }

    /** Submit the confirmed approval or rejection and keep failures visible for review. */
    async function handleRegistrationSubmit() {
        if (
            registrationAction === null ||
            submittingRef.current ||
            loading ||
            error
        ) {
            return;
        }

        const { staffId, action } = registrationAction;

        if (!pendingStaff.some((staff) => staff.id === staffId)) {
            setRegistrationAction(null);
            setActionError("This registration is no longer available.");
            return;
        }

        submittingRef.current = true;
        setSubmitting(true);
        setActionError(null);
        setActionSuccess("");

        let data;

        try {
            if (action === "approve") {
                data = await approveRegistration(staffId);
            } else {
                data = await rejectRegistration(staffId);
            }
        } catch (err) {
            setActionError(err.message);
            setRegistrationAction(null);

            submittingRef.current = false;
            setSubmitting(false);

            onRetry();
            return;
        }

        const message =
            data?.message ??
            `Registration ${action === "approve"
                ? "approved"
                : "rejected"} successfully.`;

        setRegistrationAction(null);
        setActionSuccess(message);

        submittingRef.current = false;
        setSubmitting(false);

        onSuccess(message);
    }

    return (
        <dialog
            ref={dialogRef}
            className="pending-staff-modal"
            aria-labelledby="pending-staff-title"
            onClick={handleOverlayClick}
            onCancel={handleCancel}
        >
            <div className="pending-staff-content">

                <header className="pending-staff-header">

                    <div className="pending-staff-header-icon">
                        <span className="material-symbols-outlined">
                            person_add
                        </span>
                    </div>

                    <div className="pending-staff-heading">
                        <h2 id="pending-staff-title">
                            Pending Staff Approvals
                        </h2>

                        <p>
                            Review and manage staff registration requests.
                        </p>
                    </div>

                    <button
                        type="button"
                        className="pending-staff-close"
                        aria-label="Close pending staff approvals"
                        onClick={closeModal}
                    >
                        <span className="material-symbols-outlined">
                            close
                        </span>
                    </button>

                </header>

                <div className="pending-staff-body">

                    {loading && (
                        <p className="pending-staff-message">
                            Loading pending registrations...
                        </p>
                    )}

                    {!loading && error && (
                        <div
                            className="pending-staff-error"
                            role="alert"
                        >
                            <p>{error}</p>

                            <button
                                type="button"
                                onClick={onRetry}
                            >
                                Retry
                            </button>
                        </div>
                    )}

                    {!loading && !error &&
                        pendingStaff.length === 0 && (
                        <div className="pending-staff-empty">

                            <span className="material-symbols-outlined">
                                task_alt
                            </span>

                            <h3>No pending approvals</h3>

                            <p>
                                All registration requests have been processed.
                            </p>

                        </div>
                    )}

                    {!loading && !error &&
                        pendingStaff.length > 0 && (
                        <div className="pending-staff-count">
                            {pendingStaff.length} pending{" "}
                            {pendingStaff.length === 1
                                ? "registration request"
                                : "registration requests"}
                        </div>
                    )}

                    {!loading && !error &&
                        pendingStaff.map((staff) => (
                            <article
                                key={staff.id}
                                className="pending-staff-card"
                            >

                                <div className="pending-staff-profile">

                                    <div className="users-avatar pending-staff-avatar">
                                        {staff.avatar ? (
                                            <img
                                                src={staff.avatar}
                                                alt=""
                                            />
                                        ) : (
                                            getInitials(staff.name)
                                        )}
                                    </div>

                                    <div className="pending-staff-identity">
                                        <h3>{staff.name}</h3>
                                        <p>{staff.email}</p>
                                    </div>

                                    <span className="pending-staff-status">
                                        Pending
                                    </span>

                                </div>

                                <div className="pending-staff-information">

                                    <div className="pending-staff-field">
                                        <span className="material-symbols-outlined">
                                            badge
                                        </span>

                                        <div>
                                            <p>Requested Profession</p>

                                            <strong>
                                                {staff.requested_role_name
                                                    ?? "Not available"}
                                            </strong>
                                        </div>
                                    </div>

                                    <div className="pending-staff-field">
                                        <span className="material-symbols-outlined">
                                            apartment
                                        </span>

                                        <div>
                                            <p>Requested Department</p>

                                            <strong>
                                                {staff.requested_department_name
                                                    ?? "Not available"}
                                            </strong>
                                        </div>
                                    </div>

                                    <div className="pending-staff-field">
                                        <span className="material-symbols-outlined">
                                            calendar_month
                                        </span>

                                        <div>
                                            <p>Registration Date</p>

                                            <strong>
                                                {staff.date_joined &&
                                                !Number.isNaN(
                                                    new Date(staff.date_joined).getTime()
                                                )
                                                    ? new Date(
                                                        staff.date_joined
                                                    ).toLocaleDateString("en-US", {
                                                        year: "numeric",
                                                        month: "long",
                                                        day: "numeric",
                                                    })
                                                    : "Not available"}
                                            </strong>
                                        </div>
                                    </div>

                                </div>

                                {registrationAction?.staffId === staff.id ? (
                                    <div className="pending-registration-confirmation">

                                        <h4>
                                            {registrationAction.action === "approve"
                                                ? "Approve registration?"
                                                : "Reject registration?"}
                                        </h4>

                                        <p>
                                            {registrationAction.action === "approve"
                                                ? `${staff.name} will gain access to CareFlow and join the requested department.`
                                                : `${staff.name}'s registration will be rejected and access to CareFlow will remain blocked.`}
                                        </p>

                                        <div className="pending-staff-actions">

                                            <button
                                                type="button"
                                                className="pending-registration-cancel"
                                                onClick={cancelRegistrationAction}
                                                disabled={submitting}
                                            >
                                                Cancel
                                            </button>

                                            <button
                                                type="button"
                                                className={
                                                    registrationAction.action === "approve"
                                                        ? "pending-staff-approve"
                                                        : "pending-registration-confirm-reject"
                                                }
                                                onClick={handleRegistrationSubmit}
                                                disabled={submitting || loading}
                                            >
                                                {submitting
                                                    ? registrationAction.action === "approve"
                                                        ? "Approving..."
                                                        : "Rejecting..."
                                                    : registrationAction.action === "approve"
                                                        ? "Confirm Approval"
                                                        : "Confirm Rejection"}
                                            </button>

                                        </div>
                                    </div>
                                ) : (
                                    <footer className="pending-staff-actions">

                                        <button
                                            type="button"
                                            className="pending-staff-reject"
                                            disabled={submitting || registrationAction !== null}
                                            onClick={() =>
                                                selectRegistrationAction(staff.id, "reject")
                                            }
                                        >
                                            <span className="material-symbols-outlined">
                                                close
                                            </span>

                                            Reject
                                        </button>

                                        <button
                                            type="button"
                                            className="pending-staff-approve"
                                            disabled={submitting || registrationAction !== null}
                                            onClick={() =>
                                                selectRegistrationAction(staff.id, "approve")
                                            }
                                        >
                                            <span className="material-symbols-outlined">
                                                check
                                            </span>

                                            Approve
                                        </button>

                                    </footer>
                                )}
                            </article>
                        )
                    )}

                </div>
            </div>
        </dialog>
    );
}

export default PendingStaffModal;