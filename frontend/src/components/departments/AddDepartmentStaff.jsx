import { useState, useEffect, useRef } from "react";

import { getStaffMembers } from "../../api/users";
import { addDepartmentMember } from "../../api/departments";

import StaffSelector from "../common/StaffSelector";

/**
 * Select and add staff to the supplied department.
 * Exclude existing members from the choices and report busy state and successful assignment to the parent.
 */
function AddDepartmentStaff({
    departmentId,
    members,
    onCancel,
    onAssigned,
    onBusyChange,
}) {
    const [staffMembers, setStaffMembers] = useState([]);
    const [selectedId, setSelectedId] = useState("");

    const [loading, setLoading] = useState(true);
    const [submitting, setSubmitting] = useState(false);
    const [loadError, setLoadError] = useState(null);
    const [submitError, setSubmitError] = useState(null);
    const [retryVersion, setRetryVersion] = useState(0);

    const submittingRef = useRef(false);

    useEffect(() => {
        let ignore = false;

        /** Load the staff directory for candidate selection and discard obsolete responses. */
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
                    setLoadError(
                        err.message || "Failed to retrieve staff members."
                    );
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

    const assignedUserIds = new Set(
        members.map((member) => member.user)
    );

    const eligibleStaff = staffMembers.filter(
        (staff) =>
            staff.is_active === true &&
            ["Doctor", "Nurse"].includes(staff.profession) &&
            !assignedUserIds.has(staff.id)
    );

    const selectedStaff = eligibleStaff.find(
        (staff) => String(staff.id) === selectedId
    );

    function retry() {
        setLoading(true);
        setLoadError(null);
        setSubmitError(null);
        setSelectedId("");
        setStaffMembers([]);

        setRetryVersion((previous) => previous + 1);
    }

    /** Submit the selected membership once and report the server result to the parent. */
    async function handleAssign() {
        if (
            submittingRef.current ||
            loading ||
            loadError ||
            !selectedStaff
        ) {
            return;
        }

        submittingRef.current = true;
        onBusyChange(true);

        setSubmitting(true);
        setSubmitError(null);

        try {
            await addDepartmentMember(
                departmentId,
                selectedStaff.id
            );

        } catch (err) {
            setSubmitError(
                err.message || "Failed to assign staff member."
            );

            return;

        } finally {
            submittingRef.current = false;
            setSubmitting(false);
            onBusyChange(false);
        }

        onAssigned(
            `${selectedStaff.name} assigned successfully.`
        );
    }

    return (
        <div className="department-add-staff-panel">

            <div className="department-add-staff-header">

                <h4>Add Staff Member</h4>

                <button
                    type="button"
                    className="department-modal-close"
                    aria-label="Close staff selector"
                    onClick={onCancel}
                    disabled={submitting}
                >
                    <span className="material-symbols-outlined">
                        close
                    </span>
                </button>

            </div>

            {submitError && (
                <div
                    className="department-form-error"
                    role="alert"
                >
                    {submitError}
                </div>
            )}

            {loading ? (
                <p>Loading eligible staff members...</p>

            ) : loadError ? (
                <div
                    className="department-form-error"
                    role="alert"
                >
                    <span>{loadError}</span>

                    <button
                        type="button"
                        className="department-form-cancel"
                        onClick={retry}
                    >
                        Retry
                    </button>
                </div>

            ) : eligibleStaff.length === 0 ? (
                <p>No eligible staff members available.</p>

            ) : (
                <StaffSelector
                    staffMembers={eligibleStaff}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                    inputId="department-add-staff-search"
                    disabled={submitting}
                />
            )}

            <div className="department-add-staff-actions">

                <button
                    type="button"
                    className="department-form-cancel"
                    onClick={onCancel}
                    disabled={submitting}
                >
                    Cancel
                </button>

                <button
                    type="button"
                    className="department-form-submit"
                    onClick={handleAssign}
                    disabled={
                        loading ||
                        submitting ||
                        !!loadError ||
                        !selectedStaff
                    }
                >
                    <span className="material-symbols-outlined">
                        person_add
                    </span>

                    {submitting ? "Assigning..." : "Assign"}

                </button>

            </div>

        </div>
    );
}

export default AddDepartmentStaff;
