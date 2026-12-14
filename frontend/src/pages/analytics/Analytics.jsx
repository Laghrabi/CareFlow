import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import "../../styles/Dashboard.css";
import "../../styles/Analytics.css";
import StatCard from "../../components/common/StatCard";
import { useState, useEffect } from "react";
import { getAnalyticsSummary, exportAnalytics } from "../../api/analytics";
import { getCurrentUser, getDepartments } from "../../api/auth";

export default function Analytics() {

    const [analytics, setAnalytics] = useState(null);
    const [startDate, setStartDate] = useState("");
    const [endDate, setEndDate] = useState("");
    const [error, setError] = useState("");
    const closureRate = analytics?.closure_rate ?? 0;
    const totalCases = analytics?.total_cases ?? 0;
    const closedCases = analytics?.closed_cases ?? 0;
    const openCases = totalCases - closedCases;

    const activeTasks = analytics?.active_tasks ?? 0;
    const atRiskTasks = analytics?.blocked_or_overdue ?? 0;
    const otherActiveTasks = activeTasks - atRiskTasks;
    const atRiskRate = activeTasks > 0 ? (atRiskTasks / activeTasks) * 100 : 0;


    const [departmentId, setDepartmentId] = useState("");
    const [departments, setDepartments] = useState([]);

    function resetFilters() {
        setStartDate("");
        setEndDate("");
        setDepartmentId("");
    }

async function handleExport() {

    if (startDate && endDate && startDate > endDate) {
        setError("End date must be after or equal to start date.");
        return;
    }
    try {
        const blob = await exportAnalytics(startDate, endDate, departmentId);
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "analytics.csv";
        link.click();
        URL.revokeObjectURL(url);

    } catch (error) {
        setError(error.message);
    }
}

useEffect(() => {

    async function loadDepartments() {
        try {
            const user = await getCurrentUser();
            const isAdmin = user.is_superuser || user.is_department_admin;
            let data;
            if (isAdmin)
                data = await getDepartments();
            else 
                data = user.department_memberships.map(membership => ({ id: membership.department_id, name: membership.department_name}));

            setDepartments(data);

        } catch (error) {
            console.error(error);
        }
    }

    loadDepartments();

}, []);

useEffect(() => {

        // Remove previous data and errors
        setError("");
        setAnalytics(null);
        // Check if the dates are valid
        if (startDate && endDate && startDate > endDate) {
            setError("End date must be after or equal to start date.");
            return;
        }
        // Ignore old API responses when dates change
        let ignore = false;
        async function loadAnalytics() {
            try {
                const data = await getAnalyticsSummary(startDate, endDate, departmentId);

                    if (!ignore) {
                        setAnalytics(data);
                    }
            } catch (error) {
                    if (!ignore) {
                        setError(error.message);
                    }
                }
            }

    loadAnalytics();
    function cleanup() {
        ignore = true;
    }

    return cleanup;

    }, [startDate, endDate, departmentId]);

    return (
        <div className="cf-dashboard cf-analytics">

            <Sidebar />

        <div className="cf-page">

                <Topbar />

            <main className="cf-main">

                    <h1>CareFlow Analytics</h1>

                    <p>
                        Monitor hospital workflow performance.
                    </p>

                <section className="analytics-filters">
                    <div className="analytics-filter">
                        <label htmlFor="department">Department</label>

                        <select id="department" value={departmentId} onChange={(event) => setDepartmentId(event.target.value)}>
                            <option value="">All available departments</option>
                                {departments.map(department => (
                                    <option key={department.id} value={department.id}> {department.name} </option>
                                ))}</select>
                    </div>
                    <div className="analytics-filter">
                        <label htmlFor="start-date">Start date</label>

                        <input
                            id="start-date"
                            type="date"
                            value={startDate}
                            onChange={(event) => setStartDate(event.target.value)}
                        />
                    </div>

                    <div className="analytics-filter">
                        <label htmlFor="end-date">End date</label>

                        <input
                            id="end-date"
                            type="date"
                            value={endDate}
                            onChange={(event) => setEndDate(event.target.value)}
                        />
                    </div>
                    <button type="button" className="analytics-reset" onClick={resetFilters}> Reset filters </button>
                    <button type="button" className="analytics-reset" onClick={handleExport}> Export CSV </button>

                </section>

                {error && (<p className="analytics-error" role="alert">{error}</p>)}
                <section className="cf-stats">
                        <StatCard
                            label="TOTAL CASES"
                            icon="folder_open"
                            color="green"
                            value={analytics?.total_cases ?? "—"}
                            description="Total registered cases"
                        />
                        <StatCard
                              label="CLOSED CASES"
                              icon="check_circle"
                              color="green"
                              value={analytics?.closed_cases ?? "—"}
                              description="Successfully closed cases"
                        />

                        <StatCard
                              label="ACTIVE TASKS"
                              icon="assignment"
                              color="green"
                              value={analytics?.active_tasks ?? "—"}
                              description="Currently active tasks"
                        />

                        <StatCard
                              label="OPEN BLOCKERS"
                              icon="warning"
                              color="red"
                              value={analytics?.open_blockers ?? "—"}
                              description="Unresolved blockers"
                              warning={true}
                        />

                        <StatCard
                                label="CLOSURE RATE"
                                icon="percent"
                                color="green"
                                value={analytics?.closure_rate != null
                                    ? `${analytics.closure_rate}%`
                                    : "—"}
                                description="Percentage of closed cases" />

                            <StatCard
                                label="AVERAGE WAITING TIME"
                                icon="schedule"
                                color="green"
                                value={analytics?.average_waiting_hours != null
                                    ? `${analytics.average_waiting_hours}h`
                                    : "—"}
                                description="Average time before starting a task"/>

                            <StatCard
                                label="BLOCKED TASKS"
                                icon="block"
                                color="red"
                                value={analytics?.blocked_tasks ?? "—"}
                                description="Currently blocked tasks"
                                warning={true}/>

                            <StatCard
                                label="OVERDUE TASKS"
                                icon="timer_off"
                                color="red"
                                value={analytics?.overdue_tasks ?? "—"}
                                description="Tasks past their deadline"
                                warning={true}/>

                    </section>

                    <section className="analytics-charts">

                        <div className="analytics-chart">
                            <h2>Case performance</h2>

                            <div className="analytics-donut"style={{background: `conic-gradient(#4c8060 ${closureRate}%, #dcd8cf 0)`}}>
                                <div className="analytics-donut-center">
                                    <h2>{analytics ? `${closureRate}%`: "—"} </h2>
                                    <p>Closure rate</p>
                                </div>
                            </div>

                            <div className="analytics-chart-legend">
                                <span>Closed: {analytics ? closedCases : "—"}</span>
                                <span>Open: {analytics ? openCases : "—"}</span>
                            </div>

                        </div>
                        <div className="analytics-chart">
                            <h2>Task bottlenecks</h2>

                            <div className="analytics-donut" style={{background: `conic-gradient( #b76a48 ${atRiskRate}%, ${activeTasks > 0 ? "#4c8060" : "#dcd8cf"} 0)`}}>
                                <div className="analytics-donut-center">
                                    <h2>{analytics && activeTasks > 0 ? `${atRiskRate.toFixed(1)}%` : "—"} </h2>
                                    <p>At-risk tasks</p>
                                </div>
                            </div>
                                        
                            <div className="analytics-chart-legend">
                                <span>At risk: {analytics ? atRiskTasks : "—"}</span>
                                <span>Other: {analytics ? otherActiveTasks : "—"}</span>
                            </div>

                            </div>

                    </section>

                </main>

            </div>

        </div>
    );
}