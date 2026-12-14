export async function getStaffAnalytics() {
    const response = await fetch("/api/analytics/staff/", {
        method: "GET",
        credentials: "include",
    });

    if (response.status === 403) {
        return null;
    }

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve staff analytics (${response.status}).`
        );
    }

    const data = await response.json();

    if (
        !Number.isInteger(data.active_approved_staff) ||
        data.active_approved_staff < 0
    ) {
        throw new Error("Invalid staff analytics response.");
    }

    return data;
}

export async function getAnalyticsSummary(startDate = "", endDate = "", departmentId = "") {

    const params = new URLSearchParams();
    // Add the start date if it is not empty
    if (startDate)
        params.append("start_date", startDate);
    // Add the end date if it is not empty
    if (endDate) 
        params.append("end_date", endDate);
    if (departmentId) 
        params.append("department_id", departmentId);
    
    const response = await fetch(`/api/analytics/summary/?${params.toString()}`,{credentials: "include"});

    if (!response.ok) {
        throw new Error("Unable to load analytics");
    }

    return response.json();
}

export async function exportAnalytics(startDate = "",endDate = "",departmentId = "") {

    const params = new URLSearchParams();
    // Add the start date if it is not empty
    if (startDate)
        params.append("start_date", startDate);
    // Add the end date if it is not empty
    if (endDate) 
        params.append("end_date", endDate);
    if (departmentId) 
        params.append("department_id", departmentId);
    
    const response = await fetch(`/api/analytics/export/?${params.toString()}`,{credentials: "include"});

    if (!response.ok) {
        throw new Error("Unable to export analytics");
    }

    return response.blob();

}

async function fetchDepartmentAnalytics(endpoint) {
    const response = await fetch(endpoint, {
        method: "GET",
        credentials: "include",
    });

    if (response.status === 403) {
        return null;
    }

    if (!response.ok) {
        throw new Error(
            `Failed to retrieve department analytics (${response.status}).`
        );
    }

    return response.json();
}

export async function getDepartmentsAnalytics() {
    const data = await fetchDepartmentAnalytics(
        "/api/analytics/departments/"
    );

    if (data === null) {
        return null;
    }

    if (
        !Number.isInteger(data.total_departments) ||
        data.total_departments < 0 ||
        !Number.isInteger(data.active_departments) ||
        data.active_departments < 0 ||
        !Number.isFinite(data.active_percentage) ||
        data.active_percentage < 0 ||
        data.active_percentage > 100 ||
        !Number.isInteger(data.unassigned_staff) ||
        data.unassigned_staff < 0
    ) {
        throw new Error("Invalid departments analytics response.");
    }

    return data;
}

export async function getDepartmentAnalytics(departmentId) {
    const data = await fetchDepartmentAnalytics(
        `/api/analytics/departments/${departmentId}/`
    );

    if (data === null) {
        return null;
    }

    if (
        data.department_id !== departmentId ||
        !Number.isInteger(data.assigned_staff) ||
        data.assigned_staff < 0 ||
        !Number.isInteger(data.active_tasks) ||
        data.active_tasks < 0 ||
        !Number.isInteger(data.open_cases) ||
        data.open_cases < 0
    ) {
        throw new Error("Invalid department analytics response.");
    }

    return data;
}
