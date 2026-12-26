
export async function readResponse(response) {
  const data = await response.json().catch(() => null);

  if (response.ok && (!data || typeof data !== "object")) {
    throw new Error("The server returned an unexpected response. Please try again.");
  }

  if (!response.ok) {
    const message =
      (response.status >= 500
        ? "The authentication service is unavailable. Please try again later."
        : data?.error || data?.message || data?.detail ||
          (data && Object.values(data).flat().join(" "))) ||
      `Request failed (${response.status})`;

    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return data;
}

export async function authFetch(url, options) {
  try {
    return await fetch(url, options);
  } catch {
    throw new Error("Unable to reach the authentication service. Please try again later.");
  }
}

export async function getCsrfToken() {
  const response = await authFetch("/api/auth/csrf/", {
    credentials: "include",
  });

  const data = await readResponse(response);

  const cookie = document.cookie
    .split("; ")
    .find((item) => item.startsWith("csrftoken="));

  const token =
    data.csrfToken ||
    data.csrf_token ||
    (cookie ? decodeURIComponent(cookie.split("=")[1]) : null);

  if (!token) {
    throw new Error("Could not retrieve CSRF token.");
  }

  return token;
}

export async function writeAuth(endpoint, body, method) {
  const csrfToken = await getCsrfToken();

  let response;

  try {
    response = await authFetch(endpoint, {
      method: method,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken,
      },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(
      "The connection was interrupted. The operation may have succeeded. Please refresh and verify before retrying."
    );
  }

  return readResponse(response);
}

/**
 * Send a CSRF-protected JSON POST using the current session.
 * @param {string} endpoint Authentication or management API path.
 * @param {object} body JSON request payload.
 */
export function postAuth(endpoint, body) {
  return writeAuth(endpoint, body, "POST");
}

export function registerUser(name, email, password, roleId, departmentId) {
  return postAuth("/api/auth/register/", {
    name,
    email,
    password,
    requested_role: roleId,
    requested_department: departmentId,
  });
}

export function loginUser(email, password) {
  return postAuth("/api/auth/login/", {
    email,
    password,
  });
}

export async function getCurrentUser() {
  const response = await authFetch("/api/auth/me/", {
    credentials: "include",
  });

  return readResponse(response);
}

export async function getDepartments() {
  const response = await authFetch("/api/auth/departments/", {
    credentials: "include",
  });

  return readResponse(response);
}

export async function getRoles() {
  const response = await authFetch("/api/auth/roles/", {
    credentials: "include",
  });

  return readResponse(response);
}

export async function getDepartmentMemberships(departmentId) {
  const query = new URLSearchParams({ department_id: departmentId });

  const response = await authFetch(`/api/auth/memberships/?${query}`, {
    credentials: "include",
  });

  return readResponse(response);
}

/** Request termination of the current authenticated session. */
export function logoutUser() {
  return postAuth("/api/auth/logout/", {});
}
