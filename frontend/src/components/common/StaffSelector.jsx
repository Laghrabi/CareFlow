import { useState } from "react";

import "../../styles/StaffSelector.css";

/** Return up to two initials for a staff avatar fallback. */
function getInitials(name) {
    return name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((word) => word.charAt(0).toUpperCase())
        .join("");
}

/** Render the supplied staff member's avatar or initials. */
function StaffAvatar({ staff }) {
    return (
        <div className="staff-selector-avatar">
            {staff.avatar ? (
                <img src={staff.avatar} alt="" />
            ) : (
                getInitials(staff.name)
            )}
        </div>
    );
}

/**
 * Search the supplied staff list by name or email and show up to five matches.
 * Keep selection controlled by selectedId and report a string ID, or an empty string when cleared, through onSelect.
 */
function StaffSelector({
    staffMembers,
    selectedId,
    onSelect,
    inputId,
    disabled = false,
}) {
    const [searchQuery, setSearchQuery] = useState("");

    const normalizedQuery = searchQuery.trim().toLowerCase();

    const selectedStaff = staffMembers.find(
        (staff) => String(staff.id) === String(selectedId)
    );

    const matchingStaff = normalizedQuery.length >= 2
        ? staffMembers.filter((staff) =>
            staff.name.toLowerCase().includes(normalizedQuery) ||
            staff.email.toLowerCase().includes(normalizedQuery)
        )
        : [];

    const visibleStaff = matchingStaff.slice(0, 5);

    function selectStaff(staff) {
        onSelect(String(staff.id));
        setSearchQuery("");
    }

    function clearSelection() {
        onSelect("");
        setSearchQuery("");
    }

    return (
        <div className="staff-selector">

            {selectedStaff ? (

                <div className="staff-selector-selected">

                    <StaffAvatar staff={selectedStaff} />

                    <div className="staff-selector-information">
                        <strong>{selectedStaff.name}</strong>

                        <span>{selectedStaff.email}</span>

                        <span>
                            {selectedStaff.profession ?? "—"}
                        </span>
                    </div>

                    <span className="material-symbols-outlined staff-selector-check">
                        check_circle
                    </span>

                    <button
                        type="button"
                        className="staff-selector-clear"
                        aria-label="Remove selected staff member"
                        onClick={clearSelection}
                        disabled={disabled}
                    >
                        <span className="material-symbols-outlined">
                            close
                        </span>
                    </button>

                </div>

            ) : (

                <>

                    <div className="staff-selector-search">

                        <span className="material-symbols-outlined">
                            search
                        </span>

                        <input
                            id={inputId}
                            type="search"
                            placeholder="Search staff by name or email..."
                            value={searchQuery}
                            onChange={(event) =>
                                setSearchQuery(event.target.value)
                            }
                            disabled={disabled}
                            autoComplete="off"
                        />

                    </div>

                    {normalizedQuery.length < 2 && (
                        <p className="staff-selector-hint">
                            Type at least 2 characters to search.
                        </p>
                    )}

                    {normalizedQuery.length >= 2 && (
                        <div className="staff-selector-results">

                            {visibleStaff.length === 0 && (
                                <p className="staff-selector-empty">
                                    No matching eligible staff members.
                                </p>
                            )}

                            {visibleStaff.map((staff) => (

                                <button
                                    key={staff.id}
                                    type="button"
                                    className="staff-selector-option"
                                    onClick={() => selectStaff(staff)}
                                    disabled={disabled}
                                >

                                    <StaffAvatar staff={staff} />

                                    <div className="staff-selector-information">

                                        <strong>{staff.name}</strong>

                                        <span>{staff.email}</span>

                                        <span>
                                            {staff.profession ?? "—"}
                                        </span>

                                    </div>

                                    <span className="material-symbols-outlined staff-selector-add">
                                        add_circle
                                    </span>

                                </button>

                            ))}

                            {matchingStaff.length > 5 && (
                                <p className="staff-selector-hint staff-selector-limit">
                                    Showing 5 of {matchingStaff.length} results.
                                    Refine your search to find more specific matches.
                                </p>
                            )}

                        </div>
                    )}

                </>

            )}

        </div>
    );
}

export default StaffSelector;