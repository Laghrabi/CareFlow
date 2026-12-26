import { useState, useEffect, useRef } from "react";
import StaffSelector from "../common/StaffSelector";

import { createDepartment } from "../../api/departments";

import "../../styles/CreateDepartmentModal.css";

/**
 * Collect a department name, description, and administrator from the supplied candidates.
 * Leave validation errors in the form and notify the parent after creation.
 */
function CreateDepartmentModal({
    eligibleLeads,
    onClose,
    onSuccess,
}) {
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [administratorId, setAdministratorId] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [submitError, setSubmitError] = useState(null);

    const submittingRef = useRef(false);

    const dialogRef = useRef(null);

    useEffect(() => {
        const dialog = dialogRef.current;

        dialog.showModal();

        return () => {
            dialog.close();
        };
    }, []);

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

    /** Submit the new department and chosen administrator while preventing duplicate requests. */
    async function handleSubmit(event) {
        event.preventDefault();

        if (submittingRef.current) {
            return;
        }

        setSubmitError(null);

        const normalizedName = name.trim();
        const normalizedDescription = description.trim();
        const selectedAdministratorId = Number(administratorId);

        if (!normalizedName) {
            setSubmitError("Department name is required.");
            return;
        }

        if (normalizedName.length > 100) {
            setSubmitError(
                "Department name cannot exceed 100 characters."
            );
            return;
        }

        if (
            !Number.isSafeInteger(selectedAdministratorId) ||
            selectedAdministratorId <= 0 ||
            !eligibleLeads.some(
                (staff) => staff.id === selectedAdministratorId
            )
        ) {
            setSubmitError("Please select an eligible department lead.");
            return;
        }

        submittingRef.current = true;
        setSubmitting(true);

        try {
            await createDepartment(
                normalizedName,
                normalizedDescription,
                selectedAdministratorId
            );
        } catch (err) {
            setSubmitError(
                err.message || "Failed to create department."
            );
            return;
        } finally {
            submittingRef.current = false;
            setSubmitting(false);
        }

        dialogRef.current.close();

        onSuccess(
            `Department "${normalizedName}" created successfully.`
        );
    }

    return (
        <dialog
            ref={dialogRef}
            className="create-department-modal"
            aria-labelledby="create-department-title"
            onCancel={handleCancel}
            onClick={handleOverlayClick}
        >
            <header className="create-department-header">

                <div className="create-department-icon">
                    <span className="material-symbols-outlined">
                        domain
                    </span>
                </div>

                <div className="create-department-heading">
                    <h2 id="create-department-title">
                        Create New Department
                    </h2>

                    <p>
                        Register a new hospital department in CareFlow.
                    </p>
                </div>

                <button
                    type="button"
                    className="create-department-close"
                    aria-label="Close create department modal"
                    onClick={closeModal}
                >
                    <span className="material-symbols-outlined">
                        close
                    </span>
                </button>

            </header>

            <form onSubmit={handleSubmit}>

                <div className="create-department-body">

                    <div className="create-department-field">
                        <label htmlFor="department-name">
                            Department Name <span>*</span>
                        </label>

                        <input
                            id="department-name"
                            type="text"
                            placeholder="e.g. Cardiology"
                            value={name}
                            onChange={(event) =>
                                setName(event.target.value)
                            }
                            maxLength={100}
                            required
                            disabled={submitting}
                        />
                    </div>

                    <div className="create-department-field">
                        <label htmlFor="department-description">
                            Description (Optional)
                        </label>

                        <textarea
                            id="department-description"
                            placeholder="Describe the department's responsibilities and main functions..."
                            value={description}
                            onChange={(event) =>
                                setDescription(event.target.value)
                            }
                            rows={4}
                            disabled={submitting}
                        />
                    </div>

                    <div className="create-department-field">
                        <label htmlFor="department-administrator">
                            Department Lead <span>*</span>
                        </label>

                        <StaffSelector
                            inputId="department-administrator"
                            staffMembers={eligibleLeads}
                            selectedId={administratorId}
                            onSelect={setAdministratorId}
                            disabled={submitting}
                        />

                        <p className="create-department-hint">
                            Choose an eligible staff member to manage
                            this department.
                        </p>

                        {eligibleLeads.length === 0 && (
                            <p className="create-department-error">
                                No eligible department leads found.
                            </p>
                        )}
                    </div>

                    {submitError && (
                        <p className="create-department-error" role="alert">
                            {submitError}
                        </p>
                    )}

                    <div className="create-department-info">

                        <span className="material-symbols-outlined">
                            info
                        </span>

                        <div>
                            <strong>Automatic Department ID</strong>

                            <p>
                                CareFlow generates a unique department ID.
                                New departments are active by default.
                            </p>
                        </div>

                    </div>

                </div>

                <footer className="create-department-footer">

                    <button
                        type="button"
                        className="create-department-cancel"
                        onClick={closeModal}
                    >
                        Cancel
                    </button>

                    <button
                        type="submit"
                        className="create-department-submit"
                        disabled={submitting || eligibleLeads.length === 0}
                    >
                        {submitting
                            ? "Creating Department..."
                            : "Create Department"}
                    </button>

                </footer>

            </form>

        </dialog>
    );
}

export default CreateDepartmentModal;
