import { useState, useEffect, useRef } from "react";

import { getStaffMembers } from "../../api/users";
import { transferDepartmentAdministrator } from "../../api/departments";

import StaffSelector from "../common/StaffSelector";

import "../../styles/DepartmentModals.css";
import "../../styles/TransferDepartmentAdministratorModal.css";

/**
 * Transfer administration of the supplied department to a selected candidate.
 * Show the current administrator and report a successful transfer to the parent.
 */
function TransferDepartmentAdministratorModal({
    department,
    onClose,
    onSuccess,
}) {
    const dialogRef = useRef(null);
    const submittingRef = useRef(false);

    const [staffMembers, setStaffMembers] = useState([]);
    const [selectedId, setSelectedId] = useState("");

    const [loading, setLoading] = useState(true);
    const [submitting, setSubmitting] = useState(false);

    const [loadError, setLoadError] = useState(null);
    const [submitError, setSubmitError] = useState(null);

    const [retryVersion, setRetryVersion] = useState(0);

    useEffect(() => {
        const dialog = dialogRef.current;

        dialog.showModal();

        return () => {
            dialog.close();
        };
    }, []);

    useEffect(() => {
        let ignore = false;

        /** Load staff candidates for the transfer and discard obsolete responses. */
        async function loadStaff() {
            try {
                const data = await getStaffMembers();

                if (!Array.isArray(data)) {
                    throw new Error("Invalid staff members response.");
                }

                if (!ignore) {
                    setStaffMembers(data);
                }

            } catch (err) {
                if (!ignore) {
                    setLoadError(err.message);
                }

            } finally {
                if (!ignore) {
                    setLoading(false);
                }
            }
        }

        loadStaff();

        return () => {
            ignore = true;
        };

    }, [retryVersion]);

    const eligibleStaff = staffMembers.filter(
        (staff) =>
            staff.is_active === true &&
            staff.can_be_department_admin === true &&
            staff.id !== department.administrator?.id
    );

    const selectedStaff = eligibleStaff.find(
        (staff) => String(staff.id) === selectedId
    );

    function retry() {
        setLoading(true);
        setLoadError(null);
        setRetryVersion((previous) => previous + 1);
    }

    function closeModal() {
        if (submittingRef.current) {
            return;
        }

        dialogRef.current.close();

        onClose();
    }

    function handleCancel(event) {
        event.preventDefault();

        closeModal();
    }

    function handleOverlayClick(event) {
        if (event.target === event.currentTarget) {
            closeModal();
        }
    }

    /** Submit the selected replacement once and keep transfer errors in the dialog. */
    async function handleSubmit(event) {
        event.preventDefault();

        if (
            submittingRef.current ||
            loading ||
            loadError ||
            !selectedStaff ||
            !department.is_active ||
            !department.administrator
        ) {
            return;
        }

        submittingRef.current = true;

        setSubmitting(true);
        setSubmitError(null);

        try {
            await transferDepartmentAdministrator(
                department.id,
                selectedStaff.id
            );

        } catch (err) {
            setSubmitError(
                err.message ||
                "Failed to transfer department administration."
            );

            return;

        } finally {
            submittingRef.current = false;
            setSubmitting(false);
        }

        dialogRef.current.close();

        onSuccess(
            `Department administration transferred to ${selectedStaff.name} successfully.`
        );
    }

    return (
        <dialog
            ref={dialogRef}
            className="department-modal department-transfer-modal"
            aria-labelledby="transfer-administrator-title"
            onCancel={handleCancel}
            onClick={handleOverlayClick}
        >

            <header className="department-modal-header">

                <div className="department-modal-icon">
                    <span className="material-symbols-outlined">
                        manage_accounts
                    </span>
                </div>

                <div className="department-modal-heading">

                    <h2 id="transfer-administrator-title">
                        Transfer Administration
                    </h2>

                    <p>{department.name}</p>

                </div>

                <button
                    type="button"
                    className="department-modal-close"
                    aria-label="Close transfer administration"
                    onClick={closeModal}
                    disabled={submitting}
                >
                    <span className="material-symbols-outlined">
                        close
                    </span>
                </button>

            </header>

            <form onSubmit={handleSubmit}>

                <div className="department-transfer-body">


                    <div className="department-transfer-field">

                        <label htmlFor="current-administrator">
                            Current Administrator
                        </label>

                        <input
                            id="current-administrator"
                            type="text"
                            value={
                                department.administrator?.name ??
                                "Not assigned"
                            }
                            readOnly
                        />

                    </div>


                    <div className="department-transfer-field">

                        <label htmlFor="new-administrator">
                            New Administrator
                            <span className="department-transfer-required">
                                *
                            </span>
                        </label>

                        {loading ? (
                            <p>Loading eligible staff members...</p>

                        ) : loadError ? (
                            <div
                                className="department-form-error"
                                role="alert"
                            >
                                {loadError}

                                <button
                                    type="button"
                                    onClick={retry}
                                >
                                    Retry
                                </button>
                            </div>

                        ) : eligibleStaff.length === 0 ? (
                            <p>No eligible replacements available.</p>

                        ) : (
                            <StaffSelector
                                staffMembers={eligibleStaff}
                                selectedId={selectedId}
                                onSelect={setSelectedId}
                                inputId="new-administrator"
                                disabled={submitting}
                            />
                        )}

                    </div>


                    <div className="department-transfer-information">

                        <span className="department-transfer-information-icon">
                            i
                        </span>

                        <div>
                            <h4>
                                Transferring administration
                            </h4>

                            <p>
                                The current Administrator will lose administrative
                                authority over this department. Doctors and Nurses
                                will return to their registered clinical role.
                                Superusers without a clinical profession will be
                                removed from the department. Their CareFlow
                                account will remain unchanged.
                            </p>
                        </div>

                    </div>

                    {submitError && (
                        <div
                            className="department-form-error"
                            role="alert"
                        >
                            {submitError}
                        </div>
                    )}


                    <div className="department-transfer-footer">

                        <button
                            type="button"
                            className="department-transfer-cancel"
                            onClick={closeModal}
                            disabled={submitting}
                        >
                            Cancel
                        </button>

                        <button
                            type="submit"
                            className="department-transfer-submit"
                            disabled={
                                loading ||
                                submitting ||
                                !selectedStaff ||
                                !department.administrator
                            }
                        >
                            {submitting
                                ? "Transferring..."
                                : "Confirm Transfer"}
                        </button>

                    </div>

                </div>

            </form>

        </dialog>
    );
}

export default TransferDepartmentAdministratorModal;