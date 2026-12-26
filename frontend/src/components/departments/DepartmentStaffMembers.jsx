import { useState, useEffect, useRef } from "react";

import { getDepartmentMemberships } from "../../api/departments";
import { removeDepartmentMember } from "../../api/departments";

import AddDepartmentStaff from "./AddDepartmentStaff";

import "../../styles/DepartmentStaffMembers.css";

/** Return up to two initials for a department member without an avatar. */
function getInitials(name) {
    return name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((word) => word.charAt(0).toUpperCase())
        .join("");
}

/**
 * List and filter members of the supplied department and display optional statistics.
 * Use canManageStaff to show membership controls. The backend authorizes changes.
 */
function DepartmentStaffMembers({
    departmentId,
    statistics,
    showStatistics,
    canManageStaff,
    membershipVersion,
    onMembershipChanged,
    onBusyChange,
}) {
    const [members, setMembers] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [searchQuery, setSearchQuery] = useState("");
    const [retryVersion, setRetryVersion] = useState(0);
    const [showAddStaff, setShowAddStaff] = useState(false);
    const [successMessage, setSuccessMessage] = useState("");
    const [memberToRemove, setMemberToRemove] = useState(null);
    const [removing, setRemoving] = useState(false);
    const [removeError, setRemoveError] = useState(null);
    const removingRef = useRef(false);

    useEffect(() => {
        let ignore = false;

        const controller = new AbortController();

        /** Refresh the department roster and discard results from an obsolete request. */
        async function loadMembers() {
            setLoading(true);
            setError(null);

            try {
                const data = await getDepartmentMemberships(
                    departmentId,
                    controller.signal
                );

                if (!ignore) {
                    setMembers(data);
                }

            } catch (err) {
                if (!ignore) {
                    setError(err.message);
                }

            } finally {
                if (!ignore) {
                    setLoading(false);
                }
            }
        }

        loadMembers();

        return () => {
            ignore = true;
            controller.abort();
        };

    }, [departmentId, retryVersion, membershipVersion]);

    function retry() {
        setLoading(true);
        setError(null);

        setRetryVersion((previous) => previous + 1);
    }

    /** Refresh the roster and report a successful addition to the parent. */
    function handleStaffAssigned(message) {
        setShowAddStaff(false);
        setSearchQuery("");
        setSuccessMessage(message);
        setLoading(true);
    
        onMembershipChanged(message);
    }

    /** Select the membership to remove and prepare its confirmation dialog. */
    function openRemoveConfirmation(member) {
        if (
            !canManageStaff ||
            loading ||
            error ||
            showAddStaff ||
            removingRef.current ||
            member.role_name === "Administrator"
        ) {
            return;
        }
    
        setSuccessMessage("");
        setRemoveError(null);
        setMemberToRemove(member);
    }

    function cancelRemove() {
        if (removingRef.current) {
            return;
        }
    
        setMemberToRemove(null);
        setRemoveError(null);
    }

    /** Remove the confirmed membership, then refresh the roster and report the change. */
    async function handleRemove() {
        if (
            !canManageStaff ||
            !memberToRemove ||
            removingRef.current ||
            memberToRemove.role_name === "Administrator"
        ) {
            return;
        }
    
        const member = memberToRemove;
    
        removingRef.current = true;
        onBusyChange(true);
    
        setRemoving(true);
        setRemoveError(null);
    
        try {
            await removeDepartmentMember(member.id);
    
        } catch (err) {
            setRemoveError(
                err.message || "Failed to remove staff member."
            );
    
            return;
    
        } finally {
            removingRef.current = false;
            setRemoving(false);
            onBusyChange(false);
        }
    
        const message =
            `${member.user_name} removed from this department successfully.`;
    
        setMemberToRemove(null);
        setSuccessMessage(message);
        setLoading(true);
    
        onMembershipChanged(message);
    }

    const normalizedQuery = searchQuery.trim().toLowerCase();

    const filteredMembers = members.filter((member) =>
        member.user_name.toLowerCase().includes(normalizedQuery) ||
        member.role_name.toLowerCase().includes(normalizedQuery) ||
        (member.profession ?? "")
            .toLowerCase()
            .includes(normalizedQuery)
    );

    const columnCount = canManageStaff ? 4 : 3;

    return (
        <section className="department-members">


            <div className="department-members-header">

                <div className="department-members-heading">

                    <h3>Staff Members</h3>

                    <p>
                        Manage the staff assigned to this department.
                    </p>

                </div>

                {showStatistics && (
                    <div className="department-members-stat-card">

                        <div className="department-members-stat-icon">
                            <span className="material-symbols-outlined">
                                groups
                            </span>
                        </div>

                        <div className="department-members-stat-content">

                            <span className="department-members-stat-label">
                                Total Assigned Staff
                            </span>

                            <strong>
                                {statistics?.assigned_staff ?? "—"}
                            </strong>

                            <span className="department-members-stat-description">
                                Currently assigned to this department
                            </span>

                        </div>

                    </div>
                )}

            </div>


            <div className="department-members-toolbar">

                <div className="department-members-search">

                    <span className="material-symbols-outlined">
                        search
                    </span>

                    <input
                        type="search"
                        value={searchQuery}
                        onChange={(event) =>
                            setSearchQuery(event.target.value)
                        }
                        placeholder="Search staff members by name or role..."
                        aria-label="Search department staff members"
                    />

                </div>

                {canManageStaff && (
                    <button
                        type="button"
                        className="department-members-add"
                        onClick={() => {
                            setSuccessMessage("");
                            setShowAddStaff(true);
                        }}
                        disabled={
                            loading ||
                            error !== null ||
                            showAddStaff ||
                            removing ||
                            memberToRemove !== null
                        }
                    >
                        <span className="material-symbols-outlined">
                            person_add
                        </span>

                        Add Staff
                    </button>
                )}

            </div>

            {canManageStaff && showAddStaff && (
                <AddDepartmentStaff
                    departmentId={departmentId}
                    members={members}
                    onCancel={() => setShowAddStaff(false)}
                    onAssigned={handleStaffAssigned}
                    onBusyChange={onBusyChange}
                />
            )}

            {successMessage && (
                <div
                    className="departments-success-message"
                    role="status"
                >
                    <span className="material-symbols-outlined">
                        check_circle
                    </span>

                    <span>{successMessage}</span>

                    <button
                        type="button"
                        aria-label="Dismiss success message"
                        onClick={() => setSuccessMessage("")}
                    >
                        <span className="material-symbols-outlined">
                            close
                        </span>
                    </button>
                </div>
            )}

            {canManageStaff && memberToRemove !== null && (
                <section
                    className="department-remove-confirmation"
                    aria-labelledby="department-remove-title"
                >

                    <div className="department-remove-heading">

                        <div className="department-remove-icon">
                            <span className="material-symbols-outlined">
                                person_remove
                            </span>
                        </div>

                        <div>
                            <h4 id="department-remove-title">
                                Remove Staff Member
                            </h4>

                            <p>
                                Are you sure you want to remove{" "}
                                <strong>{memberToRemove.user_name}</strong>
                                {" "}from this department?
                            </p>
                        </div>

                    </div>

                    <p className="department-remove-description">
                        This will remove their membership from this
                        department without deleting their CareFlow account.
                    </p>

                    {removeError && (
                        <div
                            className="department-form-error"
                            role="alert"
                        >
                            {removeError}
                        </div>
                    )}

                    <div className="department-remove-actions">

                        <button
                            type="button"
                            className="department-form-cancel"
                            onClick={cancelRemove}
                            disabled={removing}
                        >
                            Cancel
                        </button>

                        <button
                            type="button"
                            className="department-remove-submit"
                            onClick={handleRemove}
                            disabled={removing}
                        >
                            <span className="material-symbols-outlined">
                                {removing ? "hourglass_empty" : "delete"}
                            </span>

                            {removing ? "Removing..." : "Remove Staff"}

                        </button>

                    </div>

                </section>
            )}


            <div className="department-members-table-wrapper">

                <table className="department-members-table">

                    <thead>

                        <tr>
                            <th>Staff Member</th>
                            <th>Role</th>
                            <th>Activity</th>

                            {canManageStaff && (
                                <th>Action</th>
                            )}
                        </tr>

                    </thead>

                    <tbody>

                        {loading && (
                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="department-members-message"
                                >
                                    Loading staff members...
                                </td>
                            </tr>
                        )}

                        {!loading && error && (
                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="department-members-error"
                                >
                                    {error}

                                    <button
                                        type="button"
                                        onClick={retry}
                                    >
                                        Retry
                                    </button>
                                </td>
                            </tr>
                        )}

                        {!loading &&
                            !error &&
                            filteredMembers.length === 0 && (

                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="department-members-message"
                                >
                                    {members.length === 0
                                        ? "No staff members assigned."
                                        : "No matching staff members."}
                                </td>
                            </tr>
                        )}

                        {!loading &&
                            !error &&
                            filteredMembers.map((member) => (

                            <tr key={member.id}>


                                <td>

                                    <div className="department-member-identity">

                                        <div className="department-member-avatar">

                                            {member.user_avatar ? (
                                                <img
                                                    src={member.user_avatar}
                                                    alt=""
                                                />
                                            ) : (
                                                getInitials(member.user_name)
                                            )}

                                        </div>

                                        <div className="department-member-info">

                                            <span className="department-member-name">
                                                {member.user_name}
                                            </span>

                                            {member.profession && (
                                                <span className="department-member-profession">
                                                    {member.profession}
                                                </span>
                                            )}

                                        </div>

                                    </div>

                                </td>


                                <td>

                                    <span className="department-member-role">
                                        {member.role_name}
                                    </span>

                                </td>


                                <td>

                                    <span
                                        className={
                                            member.is_active
                                                ? "department-member-status active"
                                                : "department-member-status inactive"
                                        }
                                    >

                                        <span className="department-member-status-dot" />

                                        {member.is_active
                                            ? "Active"
                                            : "Inactive"}

                                    </span>

                                </td>


                                {canManageStaff && (
                                    <td>

                                        <button
                                            type="button"
                                            className="department-member-remove"
                                            title={
                                                member.role_name === "Administrator"
                                                    ? "Transfer administration before removing the department leader."
                                                    : "Remove staff member"
                                            }
                                            onClick={() => openRemoveConfirmation(member)}
                                            disabled={
                                                member.role_name === "Administrator" ||
                                                loading ||
                                                error !== null ||
                                                showAddStaff ||
                                                removing ||
                                                memberToRemove !== null
                                            }
                                        >
                                            <span className="material-symbols-outlined">
                                                delete
                                            </span>

                                            Remove
                                        </button>

                                    </td>
                                )}

                            </tr>

                        ))}

                    </tbody>

                </table>

            </div>


            {canManageStaff && (
                <div className="department-members-information">

                    <span className="material-symbols-outlined department-members-information-icon">
                        info
                    </span>

                    <div>

                        <h4>Removing a staff member</h4>

                        <p>
                            Removing a staff member from this department
                            will only remove them from this department.
                            They will still exist in CareFlow and can be
                            assigned to other departments.
                        </p>

                    </div>

                </div>
            )}

        </section>
    );
}

export default DepartmentStaffMembers;
