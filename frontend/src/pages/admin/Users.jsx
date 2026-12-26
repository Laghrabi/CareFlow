import { useState, useEffect, useRef } from "react";
import Pagination from "../../components/common/Pagination";
import {
    getStaffMembers,
    getPendingStaff,
    getStaffDetails,
} from "../../api/users";
import { getStaffAnalytics } from "../../api/analytics";

import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import StatCard from "../../components/common/StatCard";
import Notifications from "../../components/common/Notifications";
import StaffDetailsModal from "../../components/users/StaffDetailsModal";
import StaffActivityModal from "../../components/users/StaffActivityModal";
import EditUserModal from "../../components/users/EditUserModal";
import DeleteUserModal from "../../components/users/DeleteUserModal";
import PendingStaffModal from "../../components/users/PendingStaffModal";

import "../../styles/Common.css";
import "../../styles/Dashboard.css";
import "../../styles/Users.css";

/** Return up to two initials for the staff avatar fallback. */
function getInitials(name) {
    return name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((word) => word.charAt(0).toUpperCase())
        .join("");
}

/**
 * Render the staff directory and its administrative workflows.
 * Apply search, activity filtering, and name sorting before pagination.
 * Use profile and API capability data for UI visibility. The backend authorizes each action.
 */
function Users() {
    const [staffMembers, setStaffMembers] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [searchQuery, setSearchQuery] = useState("");
    const [nameSort, setNameSort] = useState("asc");
    const [activityFilter, setActivityFilter] = useState("all");
    const [openMenuId, setOpenMenuId] = useState(null);
    const [selectedStaffId, setSelectedStaffId] = useState(null);
    const [staffDetails, setStaffDetails] = useState(null);
    const [loadingStaffId, setLoadingStaffId] = useState(null);
    const [staffDetailsError, setStaffDetailsError] = useState(null);

    const staffDetailsRequest = useRef(null);
    const [activityAction, setActivityAction] = useState(null);
    const [refreshVersion, setRefreshVersion] = useState(0);
    const [successMessage, setSuccessMessage] = useState("");
    const [pendingStaff, setPendingStaff] = useState([]);
    const [pendingLoading, setPendingLoading] = useState(true);
    const [pendingError, setPendingError] = useState(null);
    const [canViewPending, setCanViewPending] = useState(false);
    const [isPendingModalOpen, setIsPendingModalOpen] = useState(false);
    const [activeStaffCount, setActiveStaffCount] = useState(null);
    const [analyticsLoading, setAnalyticsLoading] = useState(true);
    const [analyticsError, setAnalyticsError] = useState(null);
    const [currentUser, setCurrentUser] = useState();
    const [editingStaff, setEditingStaff] = useState(null);
    const [deletingStaff, setDeletingStaff] = useState(null);
    const [analyticsDenied, setAnalyticsDenied] = useState(false);
    const [analyticsRetry, setAnalyticsRetry] = useState(0);
    const [showNotifications, setShowNotifications] = useState(false);
    const [notificationStatus, setNotificationStatus] = useState("loading");
    const [notificationRetry, setNotificationRetry] = useState(0);
    const [readStatus, setReadStatus] = useState({});

    const notificationButton = useRef(null);
    const canViewAnalytics = currentUser?.is_active === true &&
        (currentUser.is_superuser === true || currentUser.is_department_admin === true);
    const directoryLoading = loading || currentUser === undefined;

    useEffect(() => {
        let ignore = false;

        /** Load the staff directory and ignore responses from superseded refreshes. */
        async function loadStaffMembers() {
            try {
                const data = await getStaffMembers();

                if (!ignore) {
                    setStaffMembers(data);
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

        loadStaffMembers();

        return () => {
            ignore = true;
        };
    }, [refreshVersion]);

    useEffect(() => {
        if (!canViewAnalytics) {
            setCanViewPending(false);
            setPendingStaff([]);
            setIsPendingModalOpen(false);
            setPendingError(null);
            setPendingLoading(false);
            return;
        }

        let ignore = false;

        /** Load pending registrations after the profile indicates administrator access. */
        async function loadPendingStaff() {
            try {
                const data = await getPendingStaff();

                if (ignore) {
                    return;
                }

                if (data === null) {
                    setCanViewPending(false);
                    setPendingStaff([]);
                    setIsPendingModalOpen(false);
                } else {
                    setCanViewPending(true);
                    setPendingStaff(data);
                }
            } catch (err) {
                if (!ignore) {
                    setPendingStaff([]);
                    setPendingError(err.message);
                }
            } finally {
                if (!ignore) {
                    setPendingLoading(false);
                }
            }
        }

        setPendingLoading(true);
        loadPendingStaff();

        return () => {
            ignore = true;
        };
    }, [canViewAnalytics, refreshVersion]);

    useEffect(() => {
        if (!canViewAnalytics) {
            return;
        }

        let ignore = false;

        /** Load authorized staff counts while keeping denial separate from retryable errors. */
        async function loadStaffAnalytics() {
            try {
                const data = await getStaffAnalytics();

                if (ignore) {
                    return;
                }

                setAnalyticsDenied(data === null);
                setActiveStaffCount(data?.active_approved_staff ?? null);
            } catch (err) {
                if (!ignore) {
                    setActiveStaffCount(null);
                    setAnalyticsError(err.message);
                }
            } finally {
                if (!ignore) {
                    setAnalyticsLoading(false);
                }
            }
        }

        loadStaffAnalytics();

        return () => {
            ignore = true;
        };
    }, [canViewAnalytics, refreshVersion, analyticsRetry]);

    useEffect(() => {
        if (openMenuId === null) {
            return;
        }

        function handleOutsideClick(event) {
            if (
                event.target instanceof Element &&
                !event.target.closest(".users-actions")
            ) {
                setOpenMenuId(null);
            }
        }

        function handleEscape(event) {
            if (event.key === "Escape") {
                setOpenMenuId(null);

                document
                    .getElementById(`users-action-trigger-${openMenuId}`)
                    ?.focus();
            }
        }

        document.addEventListener("pointerdown", handleOutsideClick);
        document.addEventListener("keydown", handleEscape);

        return () => {
            document.removeEventListener("pointerdown", handleOutsideClick);
            document.removeEventListener("keydown", handleEscape);
        };
    }, [openMenuId]);

    useEffect(() => {
        return () => {
            staffDetailsRequest.current = null;
        };
    }, []);

    const normalizedQuery = searchQuery.trim().toLowerCase();

    const filteredStaffMembers = staffMembers.filter((staff) => {
        const matchesSearch =
            staff.name.toLowerCase().includes(normalizedQuery) ||
            staff.email.toLowerCase().includes(normalizedQuery);

        const matchesActivity =
            activityFilter === "all" ||
            (activityFilter === "active" && staff.is_active) ||
            (activityFilter === "inactive" && !staff.is_active);

        return matchesSearch && matchesActivity;
    }).sort((left, right) => {
        const byName = left.name.localeCompare(right.name, undefined, { sensitivity: "base" });
        return (nameSort === "asc" ? byName : -byName) || left.id - right.id;
    });

    function toggleMenu(staffId) {
        setOpenMenuId((previousId) =>
            previousId === staffId ? null : staffId
        );
    }

    /**
     * Fetch the selected staff record before opening its modal.
     * Ignore duplicate requests and responses invalidated by a directory refresh.
     */
    async function openStaffDetails(staffId) {
        if (staffDetailsRequest.current !== null) {
            return;
        }

        const request = { staffId };
        staffDetailsRequest.current = request;

        setOpenMenuId(null);
        setLoadingStaffId(staffId);
        setStaffDetailsError(null);

        try {
            const data = await getStaffDetails(staffId);

            if (staffDetailsRequest.current !== request) {
                return;
            }

            setStaffDetails(data);
            setSelectedStaffId(staffId);

        } catch (err) {
            if (staffDetailsRequest.current === request) {
                setStaffDetailsError(err.message);
            }
        } finally {
            if (staffDetailsRequest.current === request) {
                staffDetailsRequest.current = null;
                setLoadingStaffId(null);
            }
        }
    }

    /** Close staff details and return focus to the row action trigger when available. */
    function closeStaffDetails() {
        setSelectedStaffId(null);
        setStaffDetails(null);

        document
            .getElementById(`users-action-trigger-${selectedStaffId}`)
            ?.focus();
    }

    /** Open the confirmation for the selected account activity change. */
    function openActivityModal(staff, action) {
        setOpenMenuId(null);
        setSuccessMessage("");

        setActivityAction({
            staff: staff,
            action: action,
        });
    }

    function closeActivityModal() {
        setActivityAction(null);

        document
            .getElementById(
                `users-action-trigger-${activityAction?.staff.id}`
            )
            ?.focus();
    }

    /**
     * Reload staff, pending registrations, and analytics after a mutation.
     * Preserve the current search, activity filter, and sort order.
     */
    function refreshStaffDirectory() {
        setLoading(true);
        setError(null);
        setOpenMenuId(null);
        staffDetailsRequest.current = null;
        setLoadingStaffId(null);
        setStaffDetailsError(null);

        setPendingLoading(true);
        setPendingError(null);
        setPendingStaff([]);

        setAnalyticsLoading(true);
        setAnalyticsError(null);
        setActiveStaffCount(null);

        setRefreshVersion((previousVersion) =>
            previousVersion + 1
        );
    }

    /** Close the confirmation, show the result, and refresh the directory. */
    function handleActivitySuccess(message) {
        setActivityAction(null);
        setSuccessMessage(message);
        refreshStaffDirectory();
    }

    function openPendingModal() {
        setOpenMenuId(null);
        setIsPendingModalOpen(true);
    }

    function closePendingModal() {
        setIsPendingModalOpen(false);

        document
            .getElementById("users-pending-trigger")
            ?.focus();
    }

    /** Show the registration result and refresh the directory and pending list. */
    function handleRegistrationSuccess(message) {
        setSuccessMessage(message);
        refreshStaffDirectory();
    }

    function retryAnalytics() {
        setAnalyticsLoading(true);
        setAnalyticsError(null);
        setAnalyticsRetry((previous) => previous + 1);
    }

    function retryNotifications() {
        setNotificationStatus("loading");

        setNotificationRetry((attempt) => attempt + 1);
    }

    /**
     * Render the supplied page of staff or the current directory status.
     * Show row actions using the capabilities returned for each record.
     */
    function renderDirectoryTable(pageItems) {
        return (
            <table className="users-table">
                <thead>
                    <tr>
                        <th>Staff Member</th>
                        <th>Role</th>
                        <th>Activity</th>
                        <th>Actions</th>
                    </tr>
                </thead>

                <tbody>
                    {directoryLoading && (
                        <tr>
                            <td colSpan={4}
                                className="users-table-message">
                                Loading staff members...
                            </td>
                        </tr>
                    )}

                    {!directoryLoading && error && (
                        <tr>
                            <td colSpan={4}
                                className="users-table-message users-error">
                                {error}
                                <button
                                    type="button"
                                    className="users-retry-button"
                                    onClick={refreshStaffDirectory}
                                >
                                    Retry loading staff
                                </button>
                            </td>
                        </tr>
                    )}

                    {!directoryLoading && !error &&
                        staffMembers.length === 0 && (
                        <tr>
                            <td colSpan={4}
                                className="users-table-message">
                                No staff members found.
                            </td>
                        </tr>
                    )}

                    {!directoryLoading && !error &&
                        staffMembers.length > 0 &&
                        filteredStaffMembers.length === 0 && (
                        <tr>
                            <td
                                colSpan={4}
                                className="users-table-message"
                            >
                                No matching staff members.
                            </td>
                        </tr>
                    )}

                    {!directoryLoading && !error &&
                        pageItems.map((staff) => (
                        <tr key={staff.id}>
                            <td>
                                <div className="users-staff">
                                    <div className="users-avatar">
                                        {staff.avatar ? (
                                            <img
                                                src={staff.avatar}
                                                alt=""
                                            />
                                        ) : (
                                            getInitials(staff.name)
                                        )}
                                    </div>

                                    <div className="users-staff-info">
                                        <span className="users-staff-name">
                                            {staff.name}
                                        </span>

                                        <span className="users-staff-email">
                                            {staff.email}
                                        </span>
                                    </div>
                                </div>
                            </td>

                            <td>
                                <div className="users-role">
                                    <span>
                                        {staff.profession ?? "—"}
                                    </span>

                                    {staff.is_department_admin && (
                                        <span className="users-admin-badge">
                                            Administrator
                                        </span>
                                    )}
                                </div>
                            </td>

                            <td>
                                <span
                                    className={
                                        staff.is_active
                                            ? "users-activity users-active"
                                            : "users-activity users-inactive"
                                    }
                                >
                                    {staff.is_active
                                        ? "Active"
                                        : "Inactive"}
                                </span>
                            </td>

                           <td>
                                <div className="users-actions">
                                    <button
                                        type="button"
                                        id={`users-action-trigger-${staff.id}`}
                                        className="users-action-trigger"
                                        aria-label={
                                            loadingStaffId === staff.id
                                                ? `Loading details for ${staff.name}`
                                                : `Actions for ${staff.name}`
                                        }
                                        aria-expanded={openMenuId === staff.id}
                                        disabled={loadingStaffId !== null}
                                        onClick={() => toggleMenu(staff.id)}
                                    >
                                        <span className="material-symbols-outlined">
                                            {loadingStaffId === staff.id
                                                ? "hourglass_empty"
                                                : "more_horiz"}
                                        </span>
                                    </button>

                                    {openMenuId === staff.id && (
                                        <div className="users-action-menu">
                                            <button
                                                type="button"
                                                className="users-action-option"
                                                onClick={() => openStaffDetails(staff.id)}
                                            >
                                                <span className="material-symbols-outlined">
                                                    visibility
                                                </span>
                                                View Staff
                                            </button>

                                            {staff.can_edit === true && (
                                                <button
                                                    type="button"
                                                    className="users-action-option"
                                                    onClick={() => {
                                                        setOpenMenuId(null);
                                                        setEditingStaff(staff);
                                                    }}
                                                >
                                                    <span className="material-symbols-outlined" aria-hidden="true">
                                                        edit
                                                    </span>
                                                    Edit User
                                                </button>
                                            )}

                                            {staff.can_request_delete === true && (
                                                <button
                                                    type="button"
                                                    className="users-action-option users-action-deactivate"
                                                    onClick={() => {
                                                        setOpenMenuId(null);
                                                        setDeletingStaff(staff);
                                                    }}
                                                >
                                                    <span className="material-symbols-outlined" aria-hidden="true">
                                                        delete
                                                    </span>
                                                    Delete User
                                                </button>
                                            )}

                                            {staff.can_activate === true && (
                                                <button
                                                    type="button"
                                                    className="users-action-option users-action-activate"
                                                    onClick={() => openActivityModal(staff, "activate")}
                                                >
                                                    <span className="material-symbols-outlined">
                                                        person_check
                                                    </span>

                                                    Activate
                                                </button>
                                            )}

                                            {staff.can_deactivate === true && (
                                                <button
                                                    type="button"
                                                    className="users-action-option users-action-deactivate"
                                                    onClick={() => openActivityModal(staff, "deactivate")}
                                                >
                                                    <span className="material-symbols-outlined">
                                                        person_off
                                                    </span>

                                                    Deactivate
                                                </button>
                                            )}
                                        </div>
                                    )}
                                </div>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        );
    }

    return (
        <div className="cf-dashboard users-shell">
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

                <main className="cf-main">
                    <section className="cf-hero users-hero">
                        <div className="cf-hero-copy">
                            <h1>Users Management</h1>
                            <p>Manage hospital staff accounts.</p>
                        </div>

                        <div className="users-hero-actions">

                            {canViewPending && (
                                <button
                                    type="button"
                                    id="users-pending-trigger"
                                    className="users-pending-button"
                                    onClick={openPendingModal}
                                    disabled={loadingStaffId !== null}
                                >
                                    <span className="material-symbols-outlined">
                                        person_add
                                    </span>

                                    <span>Pending Staff Approvals</span>

                                    <span className="users-pending-count">
                                        {pendingLoading || pendingError
                                            ? "—"
                                            : pendingStaff.length}
                                    </span>
                                </button>
                            )}

                            {!canViewPending && pendingError && (
                                <div className="users-pending-error" role="alert">
                                    {pendingError}

                                    <button
                                        type="button"
                                        onClick={refreshStaffDirectory}
                                    >
                                        Retry
                                    </button>
                                </div>
                            )}

                        </div>
                    </section>

                    {canViewAnalytics && !analyticsDenied && (
                        <section
                            className="cf-stats users-stats"
                            aria-label="Staff statistics"
                            aria-busy={analyticsLoading}
                        >
                            <StatCard
                                label="TOTAL ACTIVE STAFF"
                                icon="groups"
                                color="green"
                                value={
                                    analyticsLoading || analyticsError
                                        ? "—"
                                        : (activeStaffCount ?? "—")
                                }
                                description={
                                    analyticsLoading
                                        ? "Loading staff statistics..."
                                        : analyticsError
                                            ? "Unable to retrieve statistics"
                                            : "Active and approved staff members"
                                }
                            />
                        </section>
                    )}

                    {successMessage && (
                        <div className="users-success-message" role="status">
                            <span className="material-symbols-outlined">
                                check_circle
                            </span>

                            <span>{successMessage}</span>

                            <button
                                type="button"
                                aria-label="Dismiss message"
                                onClick={() => setSuccessMessage("")}
                            >
                                <span className="material-symbols-outlined">
                                    close
                                </span>
                            </button>
                        </div>
                    )}

                    {staffDetailsError && (
                        <div className="users-pending-error" role="alert">
                            {staffDetailsError}

                            <button
                                type="button"
                                onClick={() => setStaffDetailsError(null)}
                            >
                                Dismiss
                            </button>
                        </div>
                    )}

                    <section className="users-directory">
                        <div className="users-directory-header">
                            <h2>Staff Directory</h2>

                            <div className="users-directory-controls">
                                <div className="users-search">
                                    <span className="material-symbols-outlined">
                                        search
                                    </span>

                                    <input
                                        type="search"
                                        placeholder="Search by name or email..."
                                        aria-label="Search staff by name or email"
                                        value={searchQuery}
                                        onChange={(event) =>
                                            setSearchQuery(event.target.value)
                                        }
                                    />
                                </div>

                                <select
                                    className="users-activity-filter"
                                    aria-label="Filter by account activity"
                                    value={activityFilter}
                                    onChange={(event) =>
                                        setActivityFilter(event.target.value)
                                    }
                                >
                                    <option value="all">All statuses</option>
                                    <option value="active">Active</option>
                                    <option value="inactive">Inactive</option>
                                </select>
                                <select
                                    className="users-activity-filter"
                                    aria-label="Sort by name"
                                    value={nameSort}
                                    onChange={(event) => setNameSort(event.target.value)}
                                >
                                    <option value="asc">Name A–Z</option>
                                    <option value="desc">Name Z–A</option>
                                </select>

                            </div>
                        </div>

                        {directoryLoading || error || !filteredStaffMembers.length ? (
                            renderDirectoryTable([])
                        ) : (
                            <Pagination key={JSON.stringify([normalizedQuery, activityFilter, nameSort])} items={filteredStaffMembers}>
                                {renderDirectoryTable}
                            </Pagination>
                        )}

                    </section>
                    {canViewAnalytics && analyticsError && (
                        <div className="users-pending-error" role="alert">
                            {analyticsError}

                            <button
                                type="button"
                                onClick={retryAnalytics}
                            >
                                Retry
                            </button>
                        </div>
                    )}

                </main>
            </div>
            {selectedStaffId !== null && (
                <StaffDetailsModal
                    key={selectedStaffId}
                    staffId={selectedStaffId}
                    staffDetails={staffDetails}
                    staffSummary={staffMembers.find(
                        (staff) => staff.id === selectedStaffId
                    )}
                    onClose={closeStaffDetails}
                    getInitials={getInitials}
                />
            )}

            {editingStaff !== null && (
                <EditUserModal
                    staff={editingStaff}
                    onClose={() => {
                        setEditingStaff(null);
                        document.getElementById(`users-action-trigger-${editingStaff.id}`)?.focus();
                    }}
                    onSuccess={() => {
                        setEditingStaff(null);
                        setSuccessMessage("Staff account updated successfully.");
                        refreshStaffDirectory();
                    }}
                />
            )}

            {deletingStaff !== null && (
                <DeleteUserModal
                    staff={deletingStaff}
                    onClose={() => {
                        setDeletingStaff(null);
                        document.getElementById(`users-action-trigger-${deletingStaff.id}`)?.focus();
                    }}
                    onSuccess={() => {
                        setDeletingStaff(null);
                        setSuccessMessage("Staff account deleted successfully.");
                        refreshStaffDirectory();
                        document.querySelector(".users-search input")?.focus();
                    }}
                />
            )}

            {activityAction !== null && (
                <StaffActivityModal
                    staff={activityAction.staff}
                    action={activityAction.action}
                    onClose={closeActivityModal}
                    onSuccess={handleActivitySuccess}
                />
            )}

            {isPendingModalOpen && canViewPending && (
                <PendingStaffModal
                    pendingStaff={pendingStaff}
                    loading={pendingLoading}
                    error={pendingError}
                    onClose={closePendingModal}
                    onRetry={refreshStaffDirectory}
                    onSuccess={handleRegistrationSuccess}
                    getInitials={getInitials}
                />
            )}
        </div>
    );
}

export default Users;
