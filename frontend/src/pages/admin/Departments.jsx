import { useState, useRef, useEffect } from "react";
import Pagination from "../../components/common/Pagination";
import {
    getDepartments,
    getCurrentUser
} from "../../api/auth";
import {
    getDepartmentsAnalytics,
    getDepartmentAnalytics,
} from "../../api/analytics";
import { getStaffMembers } from "../../api/users";
import { getDepartmentDetails } from "../../api/departments";
import StatCard from "../../components/common/StatCard";
import CreateDepartmentModal from
    "../../components/departments/CreateDepartmentModal";
import ManageDepartmentStaffModal from
    "../../components/departments/ManageDepartmentStaffModal";
import TransferDepartmentAdministratorModal from
    "../../components/departments/TransferDepartmentAdministratorModal";

import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import Notifications from "../../components/common/Notifications";

import "../../styles/Common.css";
import "../../styles/Dashboard.css";
import "../../styles/Departments.css";

/** Return up to two initials for a department lead without an avatar. */
function getInitials(name) {
    return name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((word) => word.charAt(0).toUpperCase())
        .join("");
}

/** Check whether the current profile should see administrator-level controls. */
function hasAdministratorAccess(user) {
    return (
        user?.is_active === true &&
        (
            user.is_superuser === true ||
            user.is_department_admin === true
        )
    );
}

/**
 * Check whether to show actions for an active department.
 * Allow active superusers and administrators with an active membership in that department.
 */
function canManageDepartment(user, department) {
    if (!user?.is_active || !department.is_active) {
        return false;
    }

    if (user.is_superuser === true) {
        return true;
    }

    return user.department_memberships?.some(
        (membership) =>
            membership.department_id === department.id &&
            membership.role_name === "Administrator" &&
            membership.department_is_active === true
    ) === true;
}

/**
 * Check whether to request department statistics for this profile.
 * Active administrators have broad access, while clinical staff are scoped to active memberships.
 */
function canViewDepartmentStats(user, department) {
    if (!user?.is_active) {
        return false;
    }

    if (hasAdministratorAccess(user)) {
        return true;
    }

    return department.is_active === true &&
        user.department_memberships?.some(
            (membership) =>
                membership.department_id === department.id &&
                membership.department_is_active === true &&
                ["Doctor", "Nurse"].includes(membership.role_name)
        ) === true;
}

/**
 * Render the department directory, authorized statistics, and management dialogs.
 * Search and sort the directory before pagination, while evaluating action-column visibility across the full directory.
 * Profile checks gate the interface. The backend authorizes requests independently.
 */
function Departments() {
    const [departments, setDepartments] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [refreshVersion, setRefreshVersion] = useState(0);
    const [searchQuery, setSearchQuery] = useState("");
    const [nameSort, setNameSort] = useState("asc");
    const [currentUser, setCurrentUser] = useState();
    const [openMenuId, setOpenMenuId] = useState(null);
    const [summary, setSummary] = useState(null);
    const [summaryLoading, setSummaryLoading] = useState(true);
    const [summaryError, setSummaryError] = useState(null);
    const [summaryDenied, setSummaryDenied] = useState(false);
    const [summaryRetry, setSummaryRetry] = useState(0);
    const [departmentStats, setDepartmentStats] = useState({});

    const [departmentStatsError, setDepartmentStatsError] =
    useState(false);

    const [isCreateModalOpen, setIsCreateModalOpen] =
    useState(false);

    const [eligibleLeads, setEligibleLeads] = useState([]);

    const [createLoading, setCreateLoading] = useState(false);

    const [createError, setCreateError] = useState(null);
    const [successMessage, setSuccessMessage] = useState("");

    const createRequest = useRef(null);

    const [departmentAction, setDepartmentAction] = useState(null);

    const [detailsLoadingId, setDetailsLoadingId] = useState(null);

    const [detailsError, setDetailsError] = useState(null);

    const detailsRequest = useRef(null);

    const [showNotifications, setShowNotifications] = useState(false);

    const [notificationStatus, setNotificationStatus] =
        useState("loading");

    const [notificationRetry, setNotificationRetry] = useState(0);

    const [readStatus, setReadStatus] = useState({});

    const notificationButton = useRef(null);
    const canCreateDepartment = hasAdministratorAccess(currentUser);

    useEffect(() => {
        let ignore = false;

        /**
         * Load the directory and refresh the profile after a management operation.
         * Update the department shown in an open staff dialog when it remains in the directory.
         */
        async function loadDepartments() {
            try {
                const [data, user] = await Promise.all([
                    getDepartments(),
                    refreshVersion > 0 ? getCurrentUser() : null,
                ]);

                if (!Array.isArray(data)) {
                    throw new Error("Invalid departments response.");
                }

                if (!ignore) {
                    if (refreshVersion > 0) {
                        setCurrentUser(user);
                    }
                    setDepartments(data);

                    setDepartmentAction((previous) => {
                        if (
                            previous === null ||
                            previous.mode !== "staff"
                        ) {
                            return previous;
                        }

                        const updatedDepartment = data.find(
                            (department) =>
                                department.id === previous.department.id
                        );

                        if (!updatedDepartment) {
                            return null;
                        }

                        return {
                            ...previous,
                            department: updatedDepartment,
                        };
                    });
                }
            } catch (err) {
                if (!ignore) {
                    setError(
                        err.message || "Failed to retrieve departments."
                    );
                }
            } finally {
                if (!ignore) {
                    setLoading(false);
                }
            }
        }

        loadDepartments();

        return () => {
            ignore = true;
        };
    }, [refreshVersion]);

    useEffect(() => {
        if (!canCreateDepartment) {
            return;
        }

        let ignore = false;

        /** Load the department summary and distinguish denied access from retryable errors. */
        async function loadSummary() {
            try {
                const data = await getDepartmentsAnalytics();

                if (!ignore) {
                    setSummaryDenied(data === null);
                    setSummary(data);
                    if (data === null) {
                        setSummaryError(
                            "You do not have permission to view hospital department statistics."
                        );
                    }
                }
            } catch (err) {
                if (!ignore) {
                    setSummaryError(err.message);
                }
            } finally {
                if (!ignore) {
                    setSummaryLoading(false);
                }
            }
        }

        loadSummary();

        return () => {
            ignore = true;
        };
    }, [canCreateDepartment, refreshVersion, summaryRetry]);

    useEffect(() => {
        if (loading || error || !currentUser) {
            return;
        }

        let ignore = false;

        const authorizedDepartments = departments.filter(
            (department) =>
                canViewDepartmentStats(currentUser, department)
        );

        /** Load statistics for a department selected by the page's visibility rules. */
        async function loadDepartmentStats(departmentId) {
            try {
                const data = await getDepartmentAnalytics(departmentId);

                if (data === null) {
                    throw new Error(
                        "You do not have permission to view this department's statistics."
                    );
                }

                if (!ignore) {
                    setDepartmentStats((previous) => ({
                        ...previous,
                        [departmentId]: data,
                    }));
                }
            } catch {
                if (!ignore) {
                    setDepartmentStatsError(true);
                }
            }
        }

        let index = 0;

        while (index < authorizedDepartments.length) {
            loadDepartmentStats(
                authorizedDepartments[index].id
            );

            index++;
        }

        return () => {
            ignore = true;
        };
    }, [currentUser, departments, loading, error]);

    useEffect(() => {
        if (openMenuId === null) {
            return;
        }

        function handleOutsideClick(event) {
            if (
                event.target instanceof Element &&
                !event.target.closest(".department-actions")
            ) {
                setOpenMenuId(null);
            }
        }

        function handleEscape(event) {
            if (event.key === "Escape") {
                setOpenMenuId(null);

                document
                    .getElementById(`department-action-${openMenuId}`)
                    ?.focus();
            }
        }

        document.addEventListener("pointerdown", handleOutsideClick);
        document.addEventListener("keydown", handleEscape);

        return () => {
            document.removeEventListener(
                "pointerdown",
                handleOutsideClick
            );

            document.removeEventListener(
                "keydown",
                handleEscape
            );
        };
    }, [openMenuId]);

    useEffect(() => {
        return () => {
            createRequest.current = null;
            detailsRequest.current = null;
        };
    }, []);

    const directoryLoading = loading || (currentUser === undefined && !error);
    const directoryError = error || (
        currentUser === null ? "Unable to retrieve your profile." : null
    );
    const showActions = departments.some(
        (department) => canManageDepartment(currentUser, department)
    );
    const columnCount = showActions ? 4 : 3;

    const normalizedQuery = searchQuery.trim().toLowerCase();

    const filteredDepartments = departments.filter((department) =>
        department.name.toLowerCase().includes(normalizedQuery) ||
        (department.administrator?.name ?? "")
            .toLowerCase()
            .includes(normalizedQuery)
    ).sort((left, right) => {
        const byName = left.name.localeCompare(right.name, undefined, { sensitivity: "base" });
        return (nameSort === "asc" ? byName : -byName) || left.id - right.id;
    });

    function toggleMenu(departmentId) {
        setOpenMenuId((previousId) =>
            previousId === departmentId
                ? null
                : departmentId
        );
    }

    /**
     * Load eligible administrator candidates before opening the creation form.
     * Ignore concurrent modal requests and responses invalidated by a refresh.
     */
    async function openCreateModal() {
        if (
            !canCreateDepartment ||
            createRequest.current !== null ||
            detailsRequest.current !== null ||
            departmentAction !== null
        ) {
            return;
        }

        const request = {};
        createRequest.current = request;

        setOpenMenuId(null);
        setCreateLoading(true);
        setCreateError(null);
        setSuccessMessage("");

        try {
            const staffMembers = await getStaffMembers();

            if (!Array.isArray(staffMembers)) {
                throw new Error("Invalid staff members response.");
            }

            const eligibleStaff = staffMembers.filter(
                (staff) =>
                    staff.is_active === true &&
                    staff.can_be_department_admin === true
            );

            if (createRequest.current !== request) {
                return;
            }

            setEligibleLeads(eligibleStaff);
            setIsCreateModalOpen(true);

        } catch (err) {
            if (createRequest.current === request) {
                setCreateError(err.message);
            }
        } finally {
            if (createRequest.current === request) {
                createRequest.current = null;
                setCreateLoading(false);
            }
        }
    }

    /** Close the creation form, clear its candidates, and restore focus to its trigger. */
    function closeCreateModal() {
        setIsCreateModalOpen(false);
        setEligibleLeads([]);

        document
            .getElementById("departments-create-trigger")
            ?.focus();
    }

    function handleCreateSuccess(message) {
        setSuccessMessage(message);
        refreshDepartments();
    }

    /**
     * Fetch current department details before opening staff management or transfer.
     * Recheck action visibility against the returned department and ignore stale responses.
     */
    async function openDepartmentAction(selectedDepartment, mode) {
        const departmentId = selectedDepartment.id;

        if (
            detailsRequest.current !== null ||
            createRequest.current !== null ||
            isCreateModalOpen ||
            departmentAction !== null ||
            !canManageDepartment(currentUser, selectedDepartment) ||
            (mode === "transfer" && !hasAdministratorAccess(currentUser))
        ) {
            return;
        }

        const request = { departmentId };

        detailsRequest.current = request;

        setOpenMenuId(null);
        setDetailsLoadingId(departmentId);
        setDetailsError(null);
        setSuccessMessage("");

        try {
            const department = await getDepartmentDetails(
                departmentId
            );

            if (detailsRequest.current !== request) {
                return;
            }

            if (!canManageDepartment(currentUser, department)) {
                throw new Error("You cannot manage this department.");
            }

            setDepartmentAction({ department, mode });

        } catch (err) {
            if (detailsRequest.current === request) {
                setDetailsError(
                    err.message ||
                    "Failed to retrieve department details."
                );
            }

        } finally {
            if (detailsRequest.current === request) {
                detailsRequest.current = null;
                setDetailsLoadingId(null);
            }
        }
    }

    /** Close the management dialog and restore focus to the department action trigger. */
    function closeDepartmentAction() {
        const departmentId = departmentAction?.department.id;

        setDepartmentAction(null);

        document
            .getElementById(`department-action-${departmentId}`)
            ?.focus();
    }

    function handleTransferSuccess(message) {
        setSuccessMessage(message);
        refreshDepartments();
    }

    /** Refresh the directory and statistics after a membership change while keeping the staff dialog open. */
    function handleMembershipChanged(message) {
        setSuccessMessage(message);

        setLoading(true);
        setError(null);

        setSummary(null);
        setSummaryLoading(true);
        setSummaryError(null);

        setDepartmentStats({});
        setDepartmentStatsError(false);

        setRefreshVersion((previous) => previous + 1);
    }

    /**
     * Reload the directory, profile, and statistics after a department mutation.
     * Clear open actions and invalidate in-flight modal requests.
     */
    function refreshDepartments() {
        setLoading(true);
        setError(null);
        setOpenMenuId(null);
        setCurrentUser(undefined);

        createRequest.current = null;
        setCreateLoading(false);
        setCreateError(null);
        setIsCreateModalOpen(false);
        setEligibleLeads([]);

        detailsRequest.current = null;
        setDepartmentAction(null);
        setDetailsLoadingId(null);
        setDetailsError(null);

        setSummary(null);
        setSummaryLoading(true);
        setSummaryError(null);

        setDepartmentStats({});
        setDepartmentStatsError(false);

        setRefreshVersion((previous) => previous + 1);
    }

    function retrySummary() {
        setSummaryLoading(true);
        setSummaryError(null);
        setSummaryRetry((previous) => previous + 1);
    }

    function retryNotifications() {
        setNotificationStatus("loading");
        setNotificationRetry((attempt) => attempt + 1);
    }

    /**
     * Render the supplied page of departments or the current directory status.
     * Show row actions according to the profile and each department's management scope.
     */
    function renderDirectoryTable(pageItems) {
        return (
            <div className="departments-table-wrapper">

                <table className="departments-table">

                    <thead>
                        <tr>
                            <th>Department</th>
                            <th>Department Lead</th>
                            <th>Staff Members</th>
                            {showActions && <th className="department-action-column">Actions</th>}
                        </tr>
                    </thead>

                    <tbody>

                        {directoryLoading && (
                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="departments-table-message"
                                >
                                    Loading departments...
                                </td>
                            </tr>
                        )}

                        {!directoryLoading && directoryError && (
                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="departments-table-message departments-error"
                                >
                                    {directoryError}

                                    <button
                                        type="button"
                                        onClick={refreshDepartments}
                                    >
                                        Retry
                                    </button>
                                </td>
                            </tr>
                        )}

                        {!directoryLoading && !directoryError && filteredDepartments.length === 0 && (
                            <tr>
                                <td
                                    colSpan={columnCount}
                                    className="departments-table-message"
                                >
                                    {departments.length === 0
                                        ? "No departments found."
                                        : "No matching departments."}
                                </td>
                            </tr>
                        )}

                        {!directoryLoading && !directoryError && pageItems.map((department) => (

                            <tr key={department.id}>

                                <td>
                                    <div className="department-identity">

                                        <div className="department-icon">
                                            <span className="material-symbols-outlined">
                                                domain
                                            </span>
                                        </div>

                                        <span className="department-name">
                                            {department.name}
                                        </span>

                                    </div>
                                </td>

                                <td>
                                    <div className="department-lead">

                                        <div className="department-lead-avatar">

                                            {department.administrator?.avatar ? (
                                                <img
                                                    src={department.administrator.avatar}
                                                    alt=""
                                                />
                                            ) : department.administrator?.name ? (
                                                getInitials(
                                                    department.administrator.name
                                                )
                                            ) : (
                                                <span className="material-symbols-outlined">
                                                    person
                                                </span>
                                            )}

                                        </div>

                                        <span>
                                            {department.administrator?.name
                                                ?? "Not assigned"}
                                        </span>

                                    </div>
                                </td>

                                <td>
                                    <span className="department-staff-count">
                                        {departmentStats[department.id]?.assigned_staff ?? "—"}
                                    </span>
                                </td>

                                {showActions && (
                                    <td className="department-action-column">
                                        {canManageDepartment(currentUser, department) && (
                                            <div className="department-actions">
                                                <button
                                                    type="button"
                                                    id={`department-action-${department.id}`}
                                                    className="department-action-trigger"
                                                    aria-label={
                                                        detailsLoadingId === department.id
                                                            ? `Loading details for ${department.name}`
                                                            : `Actions for ${department.name}`
                                                    }
                                                    aria-expanded={openMenuId === department.id}
                                                    disabled={detailsLoadingId !== null || createLoading}
                                                    onClick={() => toggleMenu(department.id)}
                                                >
                                                    <span className="material-symbols-outlined">
                                                        {detailsLoadingId === department.id
                                                            ? "hourglass_empty"
                                                            : "more_vert"}
                                                    </span>
                                                </button>

                                                {openMenuId === department.id && (
                                                    <div className="department-action-menu">
                                                        <button
                                                            type="button"
                                                            className="department-action-option"
                                                            onClick={() => openDepartmentAction(department, "staff")}
                                                        >
                                                            <span className="material-symbols-outlined">
                                                                group
                                                            </span>
                                                            Manage Staff
                                                        </button>

                                                        <button
                                                            type="button"
                                                            className="department-action-option"
                                                            onClick={() => openDepartmentAction(department, "transfer")}
                                                        >
                                                            <span className="material-symbols-outlined">
                                                                manage_accounts
                                                            </span>
                                                            Transfer Administration
                                                        </button>
                                                    </div>
                                                )}
                                            </div>
                                        )}
                                    </td>
                                )}

                            </tr>

                        ))}

                    </tbody>

                </table>

            </div>
        );
    }

    return (
        <div className="cf-dashboard departments-shell">

            <Sidebar />

            <div className="cf-page">

                <Topbar onProfileLoaded={setCurrentUser}>
                    <Notifications
                        showNotifications={showNotifications}
                        setShowNotifications={setShowNotifications}
                        notificationButton={notificationButton}
                        notificationStatus={notificationStatus}
                        setNotificationStatus={setNotificationStatus}
                        notificationRetry={notificationRetry}
                        retryNotifications={retryNotifications}
                        readStatus={readStatus}
                        setReadStatus={setReadStatus}
                    />
                </Topbar>

                <main className="cf-main departments-page">

                    <section className="cf-hero departments-hero">

                        <div className="cf-hero-copy">
                            <h1>Departments Management</h1>

                            <p>
                                Manage hospital departments, department leads,
                                staff assignments, and organizational information.
                            </p>
                        </div>

                        {canCreateDepartment && (
                            <button
                                type="button"
                                id="departments-create-trigger"
                                className="departments-create-button"
                                onClick={openCreateModal}
                                disabled={createLoading || detailsLoadingId !== null}
                            >
                                <span className="material-symbols-outlined">
                                    {createLoading
                                        ? "hourglass_empty"
                                        : "add_circle"}
                                </span>

                                {createLoading
                                    ? "Loading..."
                                    : "Create Department"}
                            </button>
                        )}

                    </section>

                    {canCreateDepartment && !summaryDenied && (

                        <section
                            className="cf-stats departments-stats"
                            aria-label="Department statistics"
                            aria-busy={summaryLoading}
                        >

                            <StatCard
                                label="TOTAL DEPARTMENTS"
                                icon="domain"
                                color="green"
                                value={summary?.total_departments ?? "—"}
                                description={
                                    summaryLoading
                                        ? "Loading statistics..."
                                        : summaryError
                                            ? "Data unavailable"
                                            : "Registered departments"
                                }
                            />

                            <StatCard
                                label="UNASSIGNED STAFF"
                                icon="groups"
                                color="amber"
                                value={summary?.unassigned_staff ?? "—"}
                                description={
                                    summaryLoading
                                        ? "Loading statistics..."
                                        : summaryError
                                            ? "Data unavailable"
                                            : "Awaiting department assignment"
                                }
                            />

                        </section>
                    )}

                    {successMessage && (
                        <div className="departments-success-message" role="status">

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

                    {createError && (
                        <div
                            className="departments-analytics-error"
                            role="alert"
                        >
                            {createError}

                            <button
                                type="button"
                                onClick={openCreateModal}
                                disabled={createLoading}
                            >
                                Retry
                            </button>

                            <button
                                type="button"
                                onClick={() => setCreateError(null)}
                            >
                                Dismiss
                            </button>

                        </div>
                    )}

                    {detailsError && (
                        <div className="departments-analytics-error" role="alert">

                            {detailsError}

                            <button
                                type="button"
                                onClick={() => setDetailsError(null)}
                            >
                                Dismiss
                            </button>

                        </div>
                    )}

                    <section className="departments-directory">

                        <div className="departments-directory-header">

                            <div className="departments-search">

                                <span className="material-symbols-outlined">
                                    search
                                </span>

                                <input
                                    type="search"
                                    placeholder="Search departments or leads..."
                                    aria-label="Search departments or department leads"
                                    value={searchQuery}
                                    onChange={(event) => {
                                        setSearchQuery(event.target.value);
                                        setOpenMenuId(null);
                                    }}
                                />

                            </div>

                            <select
                                className="departments-name-sort"
                                aria-label="Sort by name"
                                value={nameSort}
                                onChange={(event) => setNameSort(event.target.value)}
                            >
                                <option value="asc">Name A–Z</option>
                                <option value="desc">Name Z–A</option>
                            </select>

                        </div>

                        {directoryLoading || directoryError || !filteredDepartments.length ? (
                            renderDirectoryTable([])
                        ) : (
                            <Pagination key={JSON.stringify([normalizedQuery, nameSort])} items={filteredDepartments}>
                                {renderDirectoryTable}
                            </Pagination>
                        )}

                    </section>

                    {canCreateDepartment && summaryError && (
                        <div className="departments-analytics-error" role="alert">

                            {summaryError}

                            <button
                                type="button"
                                onClick={retrySummary}
                            >
                                Retry
                            </button>

                        </div>
                    )}

                    {departmentStatsError && (
                        <div className="departments-analytics-error" role="alert">

                            Some department statistics are unavailable.

                            <button
                                type="button"
                                onClick={refreshDepartments}
                            >
                                Retry
                            </button>

                        </div>
                    )}

                </main>

            </div>

            {isCreateModalOpen && canCreateDepartment && (
                <CreateDepartmentModal
                    eligibleLeads={eligibleLeads}
                    onClose={closeCreateModal}
                    onSuccess={handleCreateSuccess}
                />
            )}

            {departmentAction?.mode === "staff" &&
                canManageDepartment(currentUser, departmentAction.department) && (
                <ManageDepartmentStaffModal
                    key={departmentAction.department.id}
                    department={departmentAction.department}
                    statistics={departmentStats[departmentAction.department.id]}
                    showStatistics={canViewDepartmentStats(currentUser, departmentAction.department)}
                    membershipVersion={refreshVersion}
                    onMembershipChanged={handleMembershipChanged}
                    onClose={closeDepartmentAction}
                />
            )}

            {departmentAction !== null &&
                departmentAction.mode === "transfer" &&
                canManageDepartment(
                    currentUser,
                    departmentAction.department
                ) && (

                <TransferDepartmentAdministratorModal
                    key={departmentAction.department.id}
                    department={departmentAction.department}
                    onClose={closeDepartmentAction}
                    onSuccess={handleTransferSuccess}
                />
            )}

        </div>
    );
}

export default Departments;
