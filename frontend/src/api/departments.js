import {
    readResponse,
    authFetch,
    getCsrfToken,
    postAuth
} from "./auth";


/**
 * Fetch and validate details for a single department.
 * @param {number} departmentId Department ID expected in the response.
 * @returns {Promise<object>} The validated department details.
 */
export async function getDepartmentDetails(departmentId) {
    const response = await fetch(
        `/api/auth/departments/${departmentId}/`,
        {
            method: "GET",
            credentials: "include",
        }
    );

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve department details (${response.status}).`
        );
    }

    const data = await response.json();

    if (
        !data ||
        data.id !== departmentId ||
        typeof data.name !== "string" ||
        typeof data.is_active !== "boolean"
    ) {
        throw new Error("Invalid department details response.");
    }

    return data;
}

/**
 * Fetch and validate the membership list for the requested department.
 * @param {number} departmentId Department ID expected on each membership.
 * @param {AbortSignal} [signal] Signal for canceling the request.
 * @returns {Promise<object[]>} The validated membership list.
 */
export async function getDepartmentMemberships(
    departmentId,
    signal
) {
    const response = await fetch(
        `/api/auth/memberships/?department_id=${departmentId}`,
        {
            method: "GET",
            credentials: "include",
            signal,
        }
    );

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve department members (${response.status}).`
        );
    }

    const data = await response.json();

    if (
        !Array.isArray(data) ||
        !data.every((member) =>
            Number.isInteger(member.id) &&
            member.department === departmentId &&
            typeof member.user_name === "string" &&
            typeof member.role_name === "string" &&
            typeof member.is_active === "boolean"
        )
    ) {
        throw new Error(
            "Invalid department memberships response."
        );
    }

    return data;
}

/**
 * Create a department and appoint its initial administrator.
 * @param {string} name Department name.
 * @param {string} description Department description.
 * @param {number|string} administratorId Selected administrator's user ID.
 */
export function createDepartment(name, description, administratorId) {
    return postAuth("/api/auth/departments/", {
        name,
        description,
        administrator: administratorId,
    });
}

/**
 * Request membership for the selected user and let the backend assign the clinical role.
 * @param {number} departmentId Target department ID.
 * @param {number} userId Staff user ID.
 */
export function addDepartmentMember(departmentId, userId) {
  return postAuth("/api/auth/memberships/", {
      user: userId,
      department: departmentId,
  });
}

/**
 * Delete the membership by ID and return null for HTTP 204.
 * If the connection drops, report that the operation may have succeeded.
 */
export async function removeDepartmentMember(membershipId) {
    const csrfToken = await getCsrfToken();

    let response;

    try {
        response = await authFetch(
            `/api/auth/memberships/${membershipId}/`,
            {
                method: "DELETE",
                credentials: "include",
                headers: {
                    "X-CSRFToken": csrfToken,
                },
            }
        );

    } catch {
        throw new Error(
            "The connection was interrupted. The staff member may have been removed. Please refresh and verify before retrying."
        );
    }

    if (response.status === 204) {
        return null;
    }

    return readResponse(response);
  }

/**
 * Request transfer of a department's administrator role to the selected user.
 * @param {number} departmentId Target department ID.
 * @param {number|string} newAdministratorId Replacement administrator's user ID.
 */
export function transferDepartmentAdministrator(
    departmentId,
    newAdministratorId
  ) {
    return postAuth(
        `/api/auth/departments/${departmentId}/transfer-administrator/`,
        {
            new_administrator: newAdministratorId,
        }
    );
  }
