import "../../styles/PrivacyPolicy.css";
import { Link } from "react-router-dom";

function PrivacyPolicy() {
    return (
        <div className="privacy-screen">
            <main className="privacy-page">
                <header className="privacy-header">
                    <h1>CareFlow Privacy Policy</h1>
                    <p className="privacy-date">Last updated: December 10, 2026</p>
                    <p>
                        CareFlow is a hospital workflow coordination platform developed
                        as part of the 42 curriculum. It helps staff manage cases,
                        assign tasks, communicate across departments and monitor
                        operational progress.
                    </p>
                    <p>
                        This policy explains what information CareFlow handles, why it
                        is used, who can access it and how it is protected. The current
                        project is intended for educational and demonstration purposes.
                        Use fictional patient and staff data for demonstrations and
                        testing. Do not enter real patient records into this deployment.
                    </p>
                    <Link to="/dashboard" className="privacy-back-link">
                        ← Back to dashboard
                    </Link>
                </header>

                <section className="privacy-section">
                    <h2>1. Information We Collect</h2>
                    <h3>Staff Account Information</h3>
                    <ul>
                        <li>Name, work email address and password information</li>
                        <li>Requested and assigned departments and professional roles</li>
                        <li>Registration approval, account activation and account status</li>
                        <li>Optional profile avatar, phone number and phone visibility preference</li>
                        <li>Account creation and login timestamps</li>
                    </ul>
                    <h3>Patient and Case Information</h3>
                    <ul>
                        <li>Patient full name, date of birth, national identity number (CNI) and gender</li>
                        <li>Case title, initial note, priority, status and responsible department</li>
                        <li>Case creator, closure information and associated timestamps</li>
                    </ul>
                    <p>
                        Patient identifiers and case notes may contain sensitive personal
                        or health-related information. Only enter fictional information
                        in this educational deployment, and avoid unnecessary identifying
                        details in free-text fields.
                    </p>
                    <h3>Workflow and Communication Information</h3>
                    <ul>
                        <li>Task descriptions, assignments, deadlines, statuses and completion times</li>
                        <li>Blocker reports, reasons, descriptions and resolution history</li>
                        <li>Case comments, authors and creation times</li>
                        <li>Notification messages, recipients, creation times and read status</li>
                    </ul>
                    <h3>Technical and Audit Information</h3>
                    <ul>
                        <li>Session and CSRF cookies used for authentication and request protection</li>
                        <li>Audit records of selected administrative actions, including the actor, affected record and timestamp</li>
                        <li>Operational logs and infrastructure metrics used for troubleshooting and monitoring</li>
                    </ul>
                </section>

                <section className="privacy-section">
                    <h2>2. How We Use Information</h2>
                    <ul>
                        <li>Register staff, manage approval and authenticate users</li>
                        <li>Manage departments, roles and access permissions</li>
                        <li>Create and coordinate cases, tasks and blocker resolutions</li>
                        <li>Support staff communication through comments and notifications</li>
                        <li>Provide operational analytics, including case closure rates, waiting times and task bottlenecks</li>
                        <li>Support accountability, diagnose technical problems and maintain the application</li>
                    </ul>
                    <p>
                        Analytics reports summarize workflow records and can be exported
                        as CSV files. These reports contain operational metrics rather
                        than a full export of personal account or patient records.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>3. Access to Information and Data Sharing</h2>
                    <p>
                        Access to protected application features requires an authenticated,
                        active and approved staff account. Roles, department memberships,
                        task assignments and workflow states determine which actions users
                        may perform.
                    </p>
                    <p>
                        In the current implementation, active and approved staff can view
                        cases, their tasks and case comments across departments. Permission
                        to create or modify workflow records is checked separately. Staff
                        must only access and use information needed for their responsibilities.
                    </p>
                    <p>
                        Department analytics are limited to eligible departmental staff,
                        while department administrators and system superusers have broader
                        analytics access. Personal notifications are accessible only to
                        their intended recipient. A staff member's phone number is shown
                        to other approved staff through the profile API only when the
                        member enables its visibility.
                    </p>
                    <p>
                        Authorized deployment operators may need access to stored records
                        and logs for maintenance, troubleshooting or administration. Users
                        must not distribute case information or exported reports through
                        unauthorized channels.
                    </p>
                    <p>
                        The frontend requests fonts and icons from Google Fonts on some
                        pages. When these resources are loaded, the browser may share
                        ordinary connection information, such as its IP address, with
                        the external provider. This is separate from CareFlow's workflow
                        data and authentication services.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>4. Authentication and Cookies</h2>
                    <p>
                        CareFlow uses Django session-based authentication. A session
                        cookie allows the application to recognize a signed-in user
                        across requests. Passwords are stored using Django's password
                        hashing mechanism rather than as plaintext account passwords.
                    </p>
                    <p>
                        The application also uses a CSRF cookie and token to protect
                        relevant requests against cross-site request forgery. These
                        cookies support authentication and application security.
                    </p>
                    <p>
                        Signing out ends the current application session. Disabling or
                        clearing the necessary cookies may prevent authentication or
                        other protected features from working correctly.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>5. Notifications and Communication</h2>
                    <p>
                        CareFlow stores notification messages with their intended
                        recipient, creation time and read status. Notifications inform
                        staff about task assignments, case updates, blockers, comments
                        and other supported administrative or workflow events.
                    </p>
                    <p>
                        Authenticated WebSocket connections deliver personal notification
                        updates through user-specific channels. Analytics updates are
                        sent separately according to the user's analytics access scope.
                        Case comments remain associated with their cases and authors,
                        where the author record is available.
                    </p>
                    <p>
                        Do not include unnecessary patient identifiers or confidential
                        details in comments or other free-text fields. Reading a
                        notification does not delete its stored record.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>6. Data Storage and Security</h2>
                    <p>
                        CareFlow stores application records in PostgreSQL and uses Redis
                        for real-time messaging. The Docker-based deployment uses an
                        Nginx reverse proxy configured for HTTPS communication.
                    </p>
                    <p>
                        The backend uses authentication, role and permission checks,
                        request validation and database transactions to protect access
                        and maintain record consistency. Infrastructure monitoring and
                        audit records support operational review and troubleshooting.
                    </p>
                    <p>
                        No security mechanism guarantees absolute protection. The
                        deployment operator is responsible for maintaining secure
                        configuration, controlling administrative access and protecting
                        stored data. Staff must keep credentials confidential, sign out
                        of shared devices and report suspected unauthorized access.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>7. Data Retention and Deletion</h2>
                    <p>
                        Closing a case, completing or cancelling a task, reading a
                        notification or deactivating a staff account does not automatically
                        delete the associated records. These records can remain stored
                        to preserve workflow history and accountability.
                    </p>
                    <p>
                        The current educational application does not implement an
                        automatic retention or deletion schedule for these application
                        records. Any removal of demonstration data or database cleanup
                        must be managed by the deployment administrator. Before real
                        use, the responsible organization would need to establish
                        appropriate retention, deletion and backup procedures.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>8. Your Information and Privacy Requests</h2>
                    <p>
                        Staff can view their account information and update supported
                        profile fields. The profile includes a preference for whether
                        their phone number may be shown to other approved staff.
                    </p>
                    <p>
                        For questions about personal information, inaccurate records,
                        access permissions, or requests to obtain or remove information,
                        contact the administrator responsible for the CareFlow deployment.
                        Requests must be assessed according to applicable requirements
                        and the organization's data-handling policies.
                    </p>
                    <p>
                        This version does not provide a dedicated self-service personal
                        data export or account-erasure workflow. The analytics CSV export
                        is an operational report, not a personal data portability tool.
                    </p>
                </section>

                <section className="privacy-section">
                    <h2>9. Policy Updates and Contact</h2>
                    <p>
                        This policy may be updated as CareFlow's features and data-handling
                        practices change. The latest version and its revision date will
                        be available on this page.
                    </p>
                    <p>
                        For privacy questions, corrections or security concerns, contact
                        the CareFlow project team or the administrator responsible for
                        your deployment. Any real hospital deployment would require a
                        separate review of its privacy obligations, access controls,
                        retention practices and designated privacy contact.
                    </p>
                </section>

                <footer className="privacy-footer">
                    <p>© 2026 CareFlow</p>
                    <Link to="/terms">Terms of Service</Link>
                    <Link to="/dashboard">Back to dashboard</Link>
                </footer>
            </main>
        </div>
    );
}

export default PrivacyPolicy;