import { authFetch, readResponse, writeAuth } from "./auth";

/**
 * Update a staff account's name and email through the administrative endpoint.
 * @param {number} staffId Staff user ID.
 * @param {{name: string, email: string}} fields Updated identity fields.
 * @returns {Promise<object>} The updated staff record.
 */
export function editStaff(staffId, { name, email }) {
    return writeAuth(`/api/auth/admin/users/${staffId}/`, { name, email }, "PATCH");
}

/**
 * Fetch the backend's deletion decision and any rejection reason.
 * @param {number} staffId Staff user ID.
 * @param {AbortSignal} [signal] Signal for canceling the request.
 * @returns {Promise<object>} The deletion eligibility response.
 */
export async function getStaffDeletionEligibility(staffId, signal) {
    const response = await authFetch(`/api/auth/admin/users/${staffId}/deletion-eligibility/`, {
        credentials: "include",
        signal,
    });
    return readResponse(response);
}

/**
 * Delete the target staff account and resolve only after an HTTP 204 response.
 * @param {number} staffId Staff user ID.
 * @returns {Promise<void>} Completion of the deletion request.
 */
export async function deleteStaff(staffId) {
    const csrfToken = await getCsrfToken();
    let response;
    try {
        response = await fetch(`/api/auth/admin/users/${staffId}/`, {
            method: "DELETE",
            credentials: "include",
            headers: { "X-CSRFToken": csrfToken },
        });
    } catch {
        throw new Error("Unable to confirm deletion. Check eligibility again before retrying.");
    }
    if (response.status !== 204) {
        await readResponse(response);
        throw new Error("Unable to confirm deletion. Check eligibility again before retrying.");
    }
}

/** Fetch the staff directory visible to the current session, including action capabilities when supplied. */
export async function getStaffMembers() {
    const response = await fetch("/api/auth/users/", {
        method: "GET",
        credentials: "include",
    });

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve staff members (${response.status})`
        );
    }

    const data = await response.json();

    return data;
}

/** Fetch the read-only staff detail record for the supplied user ID. */
export async function getStaffDetails(staffId) {
    const response = await fetch(
        `/api/auth/users/${staffId}/`,
        {
            method: "GET",
            credentials: "include",
        }
    );

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve staff details (${response.status})`
        );
    }

    const data = await response.json();

    return data;
}

/** Fetch the session's CSRF token and reject a response with no token. */
async function getCsrfToken() {
    const response = await fetch("/api/auth/csrf/", {
        method: "GET",
        credentials: "include",
    });

    if (!response.ok) {
        throw new Error("Failed to retrieve CSRF token.");
    }

    const data = await response.json();

    if (!data.csrf_token) {
        throw new Error("CSRF token is missing.");
    }

    return data.csrf_token;
}

/**
 * Send a CSRF-protected staff or registration action and return its response payload.
 * Surface backend errors and flag interrupted requests whose outcome is uncertain.
 */
async function postStaffAction(endpoint) {
    const csrfToken = await getCsrfToken();

    let response;

    try {
        response = await fetch(endpoint, {
            method: "POST",
            credentials: "include",
            headers: {
                "X-CSRFToken": csrfToken,
            },
        });
    } catch {
        throw new Error(
            "Unable to confirm the operation. Refresh the directory before retrying."
        );
    }

    const data = await response.json().catch(() => null);

    if (!response.ok) {
        throw new Error(
            data?.message ||
            data?.detail ||
            data?.error ||
            `Request failed (${response.status}).`
        );
    }

    return data;
}

/** Request activation of the staff account identified by staffId. */
export function activateStaff(staffId) {
    return postStaffAction(
        `/api/auth/admin/users/${staffId}/activate/`
    );
}

/** Request deactivation of the staff account identified by staffId. */
export function deactivateStaff(staffId) {
    return postStaffAction(
        `/api/auth/admin/users/${staffId}/deactivate/`
    );
}

/**
 * Fetch and validate the pending registration list.
 * @returns {Promise<object[]|null>} Pending registrations, or null if access is denied.
 */
export async function getPendingStaff() {
    const response = await fetch(
        "/api/auth/registrations/pending/",
        {
            method: "GET",
            credentials: "include",
        }
    );

    if (response.status === 403) {
        return null;
    }

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve pending registrations (${response.status}).`
        );
    }

    const data = await response.json();

    if (!Array.isArray(data)) {
        throw new Error("Invalid pending registrations response.");
    }

    return data;
}

/** Request approval of the pending registration identified by staffId. */
export function approveRegistration(staffId) {
    return postStaffAction(
        `/api/auth/registrations/${staffId}/approve/`
    );
}

/** Request rejection of the pending registration identified by staffId. */
export function rejectRegistration(staffId) {
    return postStaffAction(
        `/api/auth/registrations/${staffId}/reject/`
    );
}