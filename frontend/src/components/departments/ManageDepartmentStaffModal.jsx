import { useState, useEffect, useRef } from "react";
import DepartmentStaffMembers from "./DepartmentStaffMembers";

import "../../styles/DepartmentModals.css";

function ManageDepartmentStaffModal({
    department,
    statistics,
    showStatistics = false,
    membershipVersion,
    onMembershipChanged,
    onClose,
}) {
    const dialogRef = useRef(null);

    const [busy, setBusy] = useState(false);

    const busyRef = useRef(false);

    function handleBusyChange(value) {
        busyRef.current = value;
        setBusy(value);
    }

    useEffect(() => {
        const dialog = dialogRef.current;

        dialog.showModal();

        return () => {
            dialog.close();
        };
    }, []);

    function closeModal() {
        if (busyRef.current) {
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

    return (
        <dialog
            ref={dialogRef}
            className="department-modal"
            aria-labelledby="manage-department-staff-title"
            onCancel={handleCancel}
            onClick={handleOverlayClick}
        >
            <header className="department-modal-header">

                <div className="department-modal-icon">
                    <span className="material-symbols-outlined">
                        groups
                    </span>
                </div>

                <div className="department-modal-heading">

                    <h2 id="manage-department-staff-title">
                        Manage Staff
                    </h2>

                    <p>{department.name}</p>

                </div>

                <button
                    type="button"
                    className="department-modal-close"
                    aria-label="Close staff management"
                    onClick={closeModal}
                    disabled={busy}
                >
                    <span className="material-symbols-outlined">
                        close
                    </span>
                </button>

            </header>

            <div className="department-staff-modal-body">
                <DepartmentStaffMembers
                    departmentId={department.id}
                    statistics={statistics}
                    showStatistics={showStatistics}
                    canManageStaff
                    membershipVersion={membershipVersion}
                    onMembershipChanged={onMembershipChanged}
                    onBusyChange={handleBusyChange}
                />
            </div>

        </dialog>
    );
}

export default ManageDepartmentStaffModal;
