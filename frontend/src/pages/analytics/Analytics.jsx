import Sidebar from "../../components/common/Sidebar";
import Topbar from "../../components/common/Topbar";
import "../../styles/Dashboard.css";
import "../../styles/Analytics.css";
import StatCard from "../../components/common/StatCard";
import { useState, useEffect, useRef } from "react";
import { getAnalyticsSummary, exportAnalytics } from "../../api/analytics";
import { getCurrentUser, getDepartments } from "../../api/auth";
import Notifications from "../../components/common/Notifications";

export default function Analytics() {

    const [analytics, setAnalytics] = useState(null);
    const [startDate, setStartDate] = useState("");
    const [endDate, setEndDate] = useState("");
    const [error, setError] = useState("");
    const [socketRefresh, setSocketRefresh] = useState(0);
    const [departmentError, setDepartmentError] = useState("");
    const [selectedCaseSegment, setSelectedCaseSegment] = useState("closed");
    const [selectedTaskSegment, setSelectedTaskSegment] = useState("atRisk");

    const [showNotifications, setShowNotifications] = useState(false);
    const [notificationStatus, setNotificationStatus] = useState("loading");
    const [notificationRetry, setNotificationRetry] = useState(0);
    const [readStatus, setReadStatus] = useState({});

    const notificationButton = useRef(null);

    const closureRate = analytics?.closure_rate ?? 0;
    const totalCases = analytics?.total_cases ?? 0;
    const closedCases = analytics?.closed_cases ?? 0;
    const openCases = totalCases - closedCases;

    const activeTasks = analytics?.active_tasks ?? 0;
    const atRiskTasks = analytics?.blocked_or_overdue ?? 0;
    const otherActiveTasks = activeTasks - atRiskTasks;
    const atRiskRate = activeTasks > 0 ? (atRiskTasks / activeTasks) * 100 : 0;
    const openCaseRate = totalCases > 0 ? (openCases / totalCases) * 100: 0;
    const otherTaskRate = activeTasks > 0 ? (otherActiveTasks / activeTasks) * 100 : 0;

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

        } catch {
            setDepartmentError("Failed to load departments.");
        }
    }

    loadDepartments();

}, []);

useEffect(() => {
    setAnalytics(null);
}, [startDate, endDate, departmentId]);

useEffect(() => {

        // Remove previous data and errors
        setError("");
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

    }, [startDate, endDate, departmentId, socketRefresh]);

    useEffect(() => {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const url = `${protocol}//${window.location.host}/ws/analytics/`;

        let socket;
        let reconnectTimer;
        let shouldReconnect = true;

        function connect() {
            socket = new WebSocket(url);
            socket.onopen = () => {setSocketRefresh(current => current + 1);};
            socket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                
                    if (data?.type === "analytics.updated")
                        setSocketRefresh(current => current + 1);
                }
                catch {
                    return;
                }
            };
            socket.onclose = () => {
                if (shouldReconnect) 
                    reconnectTimer = setTimeout(connect, 3000);
            };
        }
        connect();
        return () => {
            shouldReconnect = false;
            clearTimeout(reconnectTimer);

            socket.onopen = null;
            socket.onmessage = null;
            socket.onclose = null;

            socket.close();
        };
    }, []);


function retryNotifications() {
    setNotificationStatus("loading");
    setNotificationRetry((attempt) => attempt + 1);
}

    return (
        <div className="cf-dashboard cf-analytics">

            <Sidebar />

        <div className="cf-page">

                    <Topbar>
                        <Notifications
                            showNotifications={showNotifications}
                            setShowNotifications={setShowNotifications}
                            notificationButton={notificationButton}
                            notificationStatus={notificationStatus}
                            setNotificationStatus={setNotificationStatus}
                            notificationRetry={notificationRetry}
                            retryNotifications={retryNotifications}
                            readStatus={readStatus}
                            setReadStatus={setReadStatus}/>
                    </Topbar>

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
                {departmentError && (<p className="analytics-error" role="alert"> {departmentError} </p>)}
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
                                    <h2>
                                        {analytics && totalCases > 0 ? selectedCaseSegment === "closed" ? `${closureRate}%`: `${openCaseRate.toFixed(2)}%`: "—"}
                                    </h2>
                                    <p>
                                        {selectedCaseSegment === "closed"? "Closure rate": "Open cases rate"}
                                    </p>
                                    
                                </div>
                            </div>

                            <div className="analytics-chart-legend">
                                <button
                                    type="button"
                                    className={selectedCaseSegment === "closed" ? "selected" : ""}
                                    aria-pressed={selectedCaseSegment === "closed"}
                                    onClick={() => setSelectedCaseSegment("closed")}
                                >
                                    Closed: {analytics ? closedCases : "—"}
                                </button>
                                <button
                                    type="button"
                                    className={selectedCaseSegment === "open" ? "selected" : ""}
                                    aria-pressed={selectedCaseSegment === "open"}
                                    onClick={() => setSelectedCaseSegment("open")}
                                >
                                    Open: {analytics ? openCases : "—"}
                                </button>
                                
                            </div>

                        </div>
                        <div className="analytics-chart">
                            <h2>Task bottlenecks</h2>

                            <div className="analytics-donut" style={{background: `conic-gradient( #e8220cff ${atRiskRate}%, ${activeTasks > 0 ? "#4c8060" : "#dcd8cf"} 0)`}}>
                                <div className="analytics-donut-center">
                                    <h2>
                                        {analytics && activeTasks > 0 ? selectedTaskSegment === "atRisk" ? `${atRiskRate.toFixed(1)}%` : `${otherTaskRate.toFixed(1)}%` : "—"}
                                    </h2>
                                    <p>
                                        {selectedTaskSegment === "atRisk" ? "At-risk tasks": "Other active tasks"}
                                    </p>
                                </div>
                            </div>
                                        
                            <div className="analytics-chart-legend">
                                <button
                                    type="button"
                                    className={selectedTaskSegment === "atRisk" ? "selected" : ""}
                                    aria-pressed={selectedTaskSegment === "atRisk"}
                                    onClick={() => setSelectedTaskSegment("atRisk")}>

                                        At risk: {analytics ? atRiskTasks : "—"}
                                    </button>
                                <button
                                    type="button"
                                    className={selectedTaskSegment === "other" ? "selected" : ""}
                                    aria-pressed={selectedTaskSegment === "other"}
                                    onClick={() => setSelectedTaskSegment("other")}>

                                    Other: {analytics ? otherActiveTasks : "—"}
                                    </button>
                            </div>

                        </div>

                    </section>

                </main>

            </div>

        </div>
    );
}