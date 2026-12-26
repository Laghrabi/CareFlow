*This project has been created as part of the 42 curriculum by sjouan, claghrab, lzari, ael-mans.*

# CareFlow — ft_transcendence

## Description

**CareFlow** is a collaborative hospital workflow management web application designed to help healthcare teams coordinate patient cases, distribute tasks across departments, identify operational bottlenecks, and monitor hospital activity.

Instead of managing patient-related work through disconnected conversations and spreadsheets, CareFlow centralizes cases, responsibilities, deadlines, task progress, and communication in one shared platform. Doctors, nurses, department administrators, and hospital administrators can access the information and actions available to their roles.

Its main features are:

- Staff registration with administrator approval and role-based access control.
- Hospital departments, staff directories, and department membership management.
- Patient case creation with an initial task, cross-department assignments, task status transitions, and case closure.
- Blocker reporting and resolution, case comments, and persistent real-time notifications.
- Interactive operational analytics with date and department filters, CSV export, and live updates.
- A containerized HTTPS deployment with a hardened web application firewall, centralized secrets management, infrastructure monitoring, and Discord alerts.

CareFlow is an educational workflow-management project, not a certified medical-record system or a clinical decision-making tool. Use fictional patient data for demonstrations.

## Team Information

| **42 login** | **Role(s)** | **Responsibilities** |
| --- | --- | --- |
| `sjouan` | Product Owner (PO), Backend & frontend developer | Workflow, collaboration and analytics backend applications; analytics frontend and Privacy Policy. |
| `claghrab` | Project Manager (PM), Backend & frontend developer | Authentication, authorization, access permissions, accounts and organizations backend applications; Users and Departments frontend pages, staff management components and logout interface. |
| `lzari` | Frontend developer | Main frontend architecture, authentication pages, dashboards, cases, tasks, shared components, API integration and Terms of Service. |
| `ael-mans` | Technical Lead / Architect, Developer, DevOps & Security Engineer | System architecture, Docker infrastructure, deployment, Nginx, TLS, WAF, Vault, monitoring and integration reviews. |

- **Product Owner (PO) — `sjouan`:** Defines the product vision, prioritizes features and validates that completed functionality meets the project goals.
- **Project Manager (PM) — `claghrab`:** Coordinates the team, organizes work and tracks progress, deadlines and blockers.

## Project Management

We divided the project into four complementary areas: accounts and authorization, workflow and collaboration, frontend development, and infrastructure/security. Analytics was developed across both the backend and frontend. Each developer was responsible for implementing, integrating and documenting their assigned features.

- **Version control:** Git and GitHub were used to track changes and integrate work through feature branches and pull requests.
- **Integration:** Backend API contracts were coordinated with the frontend. Features were merged into `main` as the accounts, workflow, analytics, UI and infrastructure evolved.
- **Work distribution:** Members collaborated across their primary areas when a feature depended on another component, particularly permissions, live events, frontend API integration and deployment.
- **Code review and testing:** Integration fixes and review-driven changes are recorded in the Git history. Account and department regression suites were developed during implementation, and frontend API and browser checks were also used. Final evaluation focuses on the running application.

- **Communication:** Discord was used for team communication and sharing project updates. GitHub branches and repository history supported work integration and review.

## Instructions

### Prerequisites

- Docker Engine 24+ with Docker Compose v2 (`docker compose`).
- GNU Make, OpenSSL and a Bash-compatible Linux environment.
- Git.
- Latest stable Google Chrome for the application and evaluation.
- A valid Discord webhook URL for Grafana alerts (required by the environment preflight script).
- Available local ports 8080, 8443 and 3000.

Python and Node.js do not need to be installed on the host for the containerized deployment.

### Setup and launch

1. Clone the repository and enter the project directory.
   ```bash
   git clone https://github.com/Laghrabi/ft_transcendence.git
   cd ft_transcendence
   ```
   If the repository is private, use your authorized GitHub access method.
2. Create the local environment file.
   ```bash
   cp .env.example .env
   ```
3. Configure `.env` with your own values. At minimum, replace the example secrets and provide a valid webhook.

   | **Variable** | **Purpose** |
   | --- | --- |
   | `DJANGO_SECRET_KEY` | Django secret key; use a strong random value. |
   | `POSTGRES_PASSWORD` | PostgreSQL password. |
   | `DJANGO_SUPERUSER_EMAIL` | Initial hospital administrator login email. |
   | `DJANGO_SUPERUSER_NAME` | Initial administrator display name. |
   | `DJANGO_SUPERUSER_PASSWORD` | Strong password satisfying Django's password validators. |
   | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` | Grafana administrator credentials. |
   | `DISCORD_WEBHOOK_URL` | Destination for Grafana firing and resolved alerts. |

   Keep the other service configuration values from the template unless you have a reason to change them. Never commit actual secrets or webhook URLs. The environment file is excluded from Git and Docker build contexts.
4. Build and launch the complete stack with a single command.
   ```bash
   make
   ```
   This runs the environment preflight check, generates local TLS certificates if needed, builds the images and starts the 11 services. Vault initializes/unseals and exposes its readiness status; Django loads its secrets, runs migrations, initializes the first superuser on an empty database and starts Daphne.
5. Check service status.
   ```bash
   make status
   ```
6. Open the application in Google Chrome.

   | **Service** | **URL** |
   | --- | --- |
   | CareFlow | [https://localhost:8443](https://localhost:8443) |
   | HTTP redirect | [http://localhost:8080](http://localhost:8080) |
   | Grafana | [https://localhost:3000](https://localhost:3000) |

   Local HTTPS uses a self-signed certificate. Chrome may show a certificate warning on first access; verify that you are connecting to your own local deployment.
   Log in to CareFlow using the initial superuser credentials configured in `.env`. Grafana uses its own configured administrator credentials.

### Makefile commands

| **Command** | **Description** |
| --- | --- |
| `make` / `make up` | Validate configuration, generate TLS certificates, build and start the stack. |
| `make status` | Display service status and health. |
| `make logs` | Follow logs for all services. |
| `make down` | Stop/remove containers without deleting persistent volumes. |
| `make restart` | Restart containers. |
| `make build` | Rebuild images without cache. |
| `make clean` | Stop containers and delete project volumes. |
| `make fclean` | Delete project volumes and generated TLS certificates. |
| `make re` | Perform a full clean rebuild. |

**Warning:** `make clean`, `make fclean` and `make re` delete persistent volumes, including database and Vault data. Use them only when a complete reset is intended.

For troubleshooting individual services:

```bash
docker compose logs -f backend
docker compose logs -f vault
docker compose logs -f nginx
```

### Basic usage

1. Use the initial superuser to create hospital departments and appoint an eligible administrator (the superuser may be appointed initially). Approved staff accounts can then be added to departments; assignment eligibility is validated by the backend.
2. Register staff through the Login/Register interface. Administrators review registration requests, approve or reject them and manage department memberships.
3. As an authorized member of a department, create a case with fictional patient details, set the priority and assign its first task to eligible staff.
4. Open **My Tasks** to start or complete assignments, report blockers and resolve them where authorized. Additional tasks may be added to an open case as work progresses.
5. Use **Cases** to inspect case details, associated tasks and comments, manage permitted assignments and close cases when all tasks are finished or cancelled.
6. Open **Analytics** to inspect workflow performance, filter by date and department, select chart segments and download the summary as CSV.
7. Use two independent browser sessions with different accounts to demonstrate live notifications and analytics updates. Open Grafana separately to inspect infrastructure metrics.

## Technical Stack

| **Layer** | **Technology** | **Purpose / choice** |
| --- | --- | --- |
| Frontend | React 19, React Router 7, Vite 8 | Component-based interfaces, client-side routing and a lightweight production build. |
| UI | CSS, Tailwind CSS tooling, Literata, Nunito Sans, Material Symbols | Shared design tokens, typography, icons and reusable layouts and components. |
| Backend | Python 3.12, Django 5.2, Django REST Framework | Modular backend, validated REST endpoints, session authentication and permission checks. |
| ORM | Django ORM | Model relationships, migrations, query filtering, constraints and transactional operations. |
| Database | PostgreSQL 16 | Relational integrity, durable storage and row-level locking for concurrent workflow updates. |
| Real-time | Django Channels, Daphne, Redis 7 | ASGI WebSockets; Redis provides the shared channel layer for event delivery across connected clients. |
| Deployment | Docker, Docker Compose, GNU Make | Reproducible multi-service deployment with dependency health checks. |
| Reverse proxy | Nginx, TLS, ModSecurity v3, OWASP CRS 4.25.2 | HTTPS frontend delivery, REST and WebSocket proxying, security headers, login rate limiting and WAF protection. |
| Secrets | HashiCorp Vault 1.15.6 | Encrypted persistent secret storage and scoped access for services. |
| Monitoring | Prometheus 2.51, Grafana 13 and four exporters | Infrastructure metrics, custom dashboards, service health and Discord alerting. |

### Architecture

```mermaid
flowchart TD
    B[Browser: React] -->|HTTPS / WSS| N[Nginx + ModSecurity WAF]
    N -->|Serves static bundle| B
    N -->|REST / WebSockets| D[Django + DRF + Channels / Daphne]
    D -->|ORM / SQL| P[(PostgreSQL)]
    D -->|Channel layer| R[(Redis)]
    V[HashiCorp Vault] -->|Runtime secrets| D
    V -->|Scoped secret files| P
    V -->|Scoped secret files| G[Grafana]
    E[Host, container, PostgreSQL and Redis exporters] --> M[Prometheus]
    M --> G
    G -->|Alert notifications| A[Discord]
```

The ASGI backend is a modular Django application, not a set of independently deployed microservices. REST APIs handle validated reads and writes; authenticated WebSocket connections deliver notification or analytics-update events. PostgreSQL is the source of truth for durable business records. Redis is the real-time message broker, not the authoritative patient/workflow database.

The deployment separates services across four Docker networks:

- `public-net`: public-facing Nginx edge.
- `app-net`: Nginx-to-backend communication.
- `data-net`: internal-only network for PostgreSQL, Redis, Vault and authorized consumers.
- `monitoring-net`: Prometheus, Grafana and exporters.

The frontend is built in a Node 22 stage and served as static assets by Nginx; the final web image does not require a Node.js server. The backend uses a multi-stage Python image. Core custom application services are configured to minimize privileges. Grafana has its own HTTPS port so monitoring remains independently accessible if the application proxy fails.

### Repository structure

```
ft_transcendence/
├── backend/
│   ├── accounts/          # Users, authentication, authorization and permissions
│   ├── audit/             # Historical migrations only
│   ├── organizations/     # Departments, roles and memberships
│   ├── workflow/          # Cases, tasks, blockers and business rules
│   ├── collaboration/     # Case comments, notifications and WebSockets
│   ├── analytics/         # Metrics, CSV export and live analytics
│   ├── config/            # Django settings, REST and ASGI routing
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/           # Backend API clients
│   │   ├── components/    # Reusable UI components
│   │   ├── pages/         # Application views
│   │   └── styles/        # Shared and page-specific styles
│   ├── tests/
│   └── package.json
├── infra/
│   ├── nginx/             # Reverse proxy, TLS and WAF
│   ├── vault/             # Secrets configuration and initialization
│   ├── monitoring/        # Prometheus and Grafana provisioning
│   └── scripts/           # Environment checks and TLS generation
├── docs/
├── .env.example
├── compose.yaml
├── Makefile
└── README.md
```

## Database Schema

The application uses PostgreSQL with Django models and migrations. The following diagram represents the main business entities; built-in Django authentication/session and migration tables are omitted for readability.

```mermaid
erDiagram
    USER ||--o{ DEPARTMENT_MEMBERSHIP : belongs_through
    DEPARTMENT ||--o{ DEPARTMENT_MEMBERSHIP : has
    ROLE ||--o{ DEPARTMENT_MEMBERSHIP : assigns
    DEPARTMENT o|--o{ USER : requested_by
    ROLE o|--o{ USER : requested_by
    DEPARTMENT ||--o{ CASE : leads
    USER ||--o{ CASE : creates
    CASE ||--o{ TASK : contains
    DEPARTMENT ||--o{ TASK : receives
    USER ||--o{ TASK : assigns
    USER ||--o{ TASK : receives
    TASK ||--o{ BLOCKER : has
    USER ||--o{ BLOCKER : reports
    CASE ||--o{ COMMENT : contains
    USER o|--o{ COMMENT : authors
    USER ||--o{ NOTIFICATION : receives
```

Each entity has an integer primary key (`id`). Foreign keys reference the associated records.

| **Entity / database table** | **Key fields (type)** | **Relationships and purpose** |
| --- | --- | --- |
| User / `accounts_user` | `name` (varchar 100), `email` (varchar 255, unique), `password` (hashed string), `avatar` (nullable varchar 500), `approval_status` (varchar 10), `is_active`, `is_superuser` (boolean) | Optional requested department and role during registration; staff accounts can hold multiple department memberships. |
| Department / `accounts_department` | `name` (varchar 100, unique case-insensitively), `description` (text), `is_active`, `accepts_new_tasks` (boolean), creation/update timestamps | Groups staff and receives cases/tasks. |
| Role / `accounts_role` | `name` (varchar 100, unique), `description` (text) | Represents department-level roles such as Administrator, Doctor and Nurse. |
| DepartmentMembership / `accounts_departmentmembership` | `user_id`, `department_id`, `role_id` (foreign keys) | Join entity; unique constraint on user and department, with a role per membership. |
| Case / `workflow_case` | `patient_full_name`, `title` (varchar 200), `date_of_birth` (date), `cni` (varchar 30), `gender` (varchar 10), `initial_note` (text), `priority`, `status` (varchar 20), creation/update/completion timestamps | References lead department, creator and optional closing user; one case has many tasks and comments. |
| Task / `workflow_task` | `title` (varchar 200), `description` (text), `status`, `previous_status` (varchar 20), `due_at`, `started_at`, `completed_at`, `cancelled_at` (nullable datetime) | References case, assigned department, original assigner and current assignee; indexed by case/status and assignee/status. |
| Blocker / `workflow_blocker` | `reason` (varchar 200), `description` (text), `priority`, `status` (varchar 20), `reported_at`, `resolved_at`, `due_at` (datetime, latter two nullable) | References the blocked task, reporter, optional resolver user/department and resolving user; indexed by task/status. |
| Comment / `collaboration_comment` | `content` (text), `created_at` (datetime) | References a case and a nullable author. |
| Notification / `collaboration_notification` | `message` (text), `created_at` (datetime), `is_read` (boolean) | References the recipient; persists notification history and read state. |

Analytics queries the existing operational tables rather than duplicating their metrics in separate analytics tables.

## Features List

| **Feature** | **Functionality** | **Contributors** |
| --- | --- | --- |
| Authentication and registration | Email/password login, reusable logout control, session handling, secure cookies, CSRF protection, registration validation and administrator approval/rejection. | `claghrab`, `lzari` |
| Authorization and permissions | Backend checks for approval status, active accounts, department membership, user roles and allowed actions on staff and workflow resources. | `claghrab`, `sjouan` (integration) |
| Users and staff administration | Staff directory with name/email search, activity filtering, name sorting and pagination; profile details, editing, approval, activation/deactivation and protected deletion. | `claghrab` |
| Department management | Create departments, search and sort the directory with pagination, inspect details, add/remove memberships, assign roles and transfer administration. | `claghrab` |
| Operational dashboard | Role-aware overview of cases, pending and completed tasks, blocked/overdue work, assigned tasks and department workload. | `sjouan` (API), `lzari` (UI) |
| Create case | Enter patient and case information; assign the first task in the same backend transaction. | `sjouan`, `lzari` |
| Cases | Search/filter case lists, inspect case details and associated tasks, update permitted information, add tasks and close eligible cases. | `sjouan`, `lzari` |
| My Tasks | Personal task list, status filters, deadlines, start/complete actions, blocker controls, and permitted reassignment/cancellation through the workflow interfaces. | `sjouan`, `lzari` |
| Blocker management | Record an impediment on an active task, track its open/resolved state, and restore a task's previous status when the last open blocker is resolved. | `sjouan`, `claghrab` (permissions), `lzari` (UI) |
| Task recovery | Dedicated exceptional reassignment/cancellation backend actions for eligible administrators when normal participants can no longer act. | `sjouan`, `claghrab` (permissions) |
| Case collaboration | Staff can read and post case comments subject to backend access rules and case status. | `sjouan`, `lzari` |
| Real-time notifications | Persist targeted notifications for supported workflow and administration events; personal inbox, unread counter, mark-as-read, and WebSocket updates with reconnection. | `sjouan`, `claghrab` (account/department events), `lzari` (UI) |
| Analytics | Role-scoped results, date and department filtering, interactive donut charts, case closure rate, average waiting time, blocked and overdue counts, CSV export and live refresh. | `sjouan`, `claghrab` (permissions) |
| Shared UI and navigation | Session-aware routing, responsive layouts, common navigation, API clients, reusable components and loading/error feedback. | `lzari`, `claghrab`, `sjouan` |
| Privacy Policy and Terms of Service | Public, project-specific legal pages linked from Login/Register. | `sjouan` (Privacy Policy), `lzari` (Terms of Service) |
| Deployment and TLS | Single-command startup, container builds, network isolation, health checks and local HTTPS. | `ael-mans` |
| WAF and secrets | ModSecurity / OWASP CRS filtering, rate limiting, security headers and Vault-managed credentials. | `ael-mans` |
| Infrastructure monitoring | Prometheus metrics, custom Grafana dashboards and Discord alerts. | `ael-mans` |

### Workflow lifecycle

```mermaid
stateDiagram-v2
    [*] --> Assigned
    Assigned --> InProgress: Start
    Assigned --> Blocked: Report blocker
    InProgress --> Blocked: Report blocker
    Blocked --> Assigned: Resolve last blocker (previously assigned)
    Blocked --> InProgress: Resolve last blocker (previously in progress)
    Assigned --> Completed: Complete
    InProgress --> Completed: Complete
    Assigned --> Cancelled: Authorized cancellation
    InProgress --> Cancelled: Authorized cancellation
    Blocked --> Cancelled: Authorized cancellation
    Completed --> [*]
    Cancelled --> [*]
```

A case is created with an initial task and contains an ordered collection of related tasks, not a literal linked-list data structure. Authorized participants can add assignments while the case remains open. A case can be closed only when it contains no tasks in an active status. Important mutation operations run in database transactions and lock the relevant rows before checking eligibility or changing state.

## Modules

The subject requires at least **14 points**, with 2 points per Major module and 1 point per Minor module. CareFlow targets **19 points (7 Major modules and 5 Minor modules)**. This is a proposed selection, not an awarded evaluation score. The two custom modules require evaluator approval. The design system and complete CRUD notification coverage must also be validated against the subject requirements.

| Subject section | Module | Type | Points | Contributors |
| --- | --- | --- | ---: | --- |
| IV.1 Web | Frontend and backend frameworks | Major | 2 | All developers |
| IV.1 Web | Real-time features using WebSockets | Major | 2 | `sjouan`, `lzari`, `claghrab` (administrative events), `ael-mans` (proxy) |
| IV.1 Web | ORM for the database | Minor | 1 | `sjouan`, `claghrab` |
| IV.3 User Management | Advanced permissions system | Major | 2 | `claghrab`, `sjouan` (workflow integration), `lzari` (UI) |
| IV.5 Cybersecurity | Hardened WAF/ModSecurity and HashiCorp Vault | Major | 2 | `ael-mans` |
| IV.7 DevOps | Monitoring with Prometheus and Grafana | Major | 2 | `ael-mans` |
| IV.8 Data and Analytics | Advanced analytics dashboard | Major | 2 | `sjouan`, `claghrab` (scope permissions) |
| IV.10 Modules of choice | Cross-department case workflow and blocker management (custom proposal) | Major | 2 | `sjouan`, `claghrab` (permissions), `lzari` |
| IV.10 Modules of choice | Staff Registration Approval and Account Lifecycle Management (custom proposal) | Minor | 1 | `claghrab` |
| IV.1 Web | Advanced search with filters, sorting and pagination | Minor | 1 | `lzari`, `claghrab` |
| IV.1 Web | Custom design system with reusable components | Minor | 1 | `lzari`, `claghrab`, `sjouan` |
| IV.1 Web | Complete notification system for creation, update and deletion (coverage to be verified) | Minor | 1 | `sjouan`, `lzari`, `claghrab` |
|  | **Target total: 7 Major + 5 Minor** |  | **19** |  |

The standard modules account for up to 16 points; the proposed custom modules account for the remaining 3 points. Excluding the custom proposals and the notification point pending verification gives a target subtotal of 15 points, still subject to validation of the design system and other modules.

### Module implementation and justification

**1. Frontend and backend frameworks — Major (2 pts).** React powers the component-based SPA and Django/DRF provide the backend's models, REST API, validation, session handling, and permissions. The separation lets the team develop frontend and backend independently while maintaining well-defined API contracts.

**2. Real-time features — Major (2 pts).** Django Channels and Daphne serve authenticated WebSockets at `/ws/notifications/` and `/ws/analytics/`. Redis groups deliver events to individual users or scoped analytics audiences. Database mutations schedule broadcasts with `transaction.on_commit`, so clients refresh after successful commits. The React clients reconnect after disconnects and refetch data. Consumer groups are cleaned up on disconnect, and account eligibility is rechecked before sending events.

**3. ORM — Minor (1 pt).** Django ORM defines models, foreign keys, uniqueness constraints, indexes, migrations and querysets for all main business entities. Transactional writes and row locks protect concurrent case/task updates and staff operations.

**4. Advanced permissions system — Major (2 pts).** The accounts application centralizes server-side authorization in `accounts/permissions.py`. Access distinguishes superusers, department administrators, doctors and nurses and considers active/approved status, memberships and workflow ownership. Staff administration provides registration approval, viewing, editing, deactivation/reactivation and eligible deletion. The frontend adapts available actions to roles, but the server remains responsible for enforcing permissions.

**5. Hardened WAF/ModSecurity and Vault — Major (2 pts).** Nginx uses ModSecurity and OWASP CRS v4 with blocking paranoia level 2, security headers and login rate limiting. Scoped WAF exclusions address legitimate clinical inputs without disabling the baseline ruleset. Vault uses encrypted persistent file storage, an internal network and per-service secret access. Django retrieves runtime credentials via a scoped token, while PostgreSQL and Grafana receive scoped secret files. The module addresses external application threats and internal credential isolation; it is not a guarantee against all attacks.

**6. Prometheus and Grafana monitoring — Major (2 pts).** Prometheus scrapes host hardware, container, database and Redis exporters every 10 seconds with seven-day retention. Grafana provisions two custom dashboards (Host & Hardware and Containers & Services), 12 panels and eight alert rules, with Discord firing/resolved notifications. Grafana is served over HTTPS with restricted access; Prometheus is not exposed publicly. The setup supports diagnosing a failure across the 11-service deployment.

**7. Advanced analytics dashboard — Major (2 pts).** The analytics service aggregates cases, tasks and blockers into operational KPIs including total/closed cases, closure rate, active tasks, blocked/overdue tasks and mean waiting time from creation to start. Date and department filters are validated on both sides. Administrators can inspect hospital-wide metrics, while clinical staff are scoped to permitted departments. Interactive donut-chart legends switch the highlighted metrics, CSV export uses the selected filters, and Channels broadcasts invalidate the displayed data when workflows change.

**8. Custom cross-department workflow — Major (2 pts, proposed for approval).** Hospital coordination requires more than a generic task CRUD interface. CareFlow associates tasks with patient cases, records who assigned and owns the work, controls cross-department assignment eligibility, maintains deadlines and status timestamps, prevents closure while work is unfinished, and supports recoveries and blocker resolution. Creating a case and its first task atomically, locking records and revalidating assignees, and restoring prior task state after blockers resolve address concurrency and consistency challenges. This combines a domain-specific lifecycle, multi-user coordination and failure recovery, providing substantial technical depth and direct operational value beyond ordinary CRUD. The custom-module classification requires evaluator approval.

**9. Staff Registration Approval and Account Lifecycle Management (Proposed Minor, 1 pt).** CareFlow requires controlled staff onboarding rather than immediately granting access after registration. New staff select a clinical profession and department, and their account remains pending until an authorized administrator reviews the request. Approval establishes the appropriate department membership and grants access; rejection removes the pending account so the applicant can register again. Approved accounts can be deactivated and reactivated through authorized administrative operations. The system uses atomic transactions, row locking and current-state validation to protect concurrent registration decisions and administrative changes. This proposal focuses on the controlled onboarding and account lifecycle workflow, distinct from the role-based access checks and user CRUD operations described in the Advanced Permissions module. Its acceptance as a separate Minor module is subject to evaluator approval, including whether it provides sufficient independent scope beyond the other modules.

**10. Advanced search functionality — Minor (1 pt).** The Users directory supports name and email search, activity filtering, alphabetical name sorting and pagination. Search and filtering are applied before pagination so results and page counts remain consistent. The Departments directory also provides search, name sorting and pagination. The shared Pagination component supports navigation between pages, and administrative statistics remain independent of the current page. `lzari` developed the reusable pagination component; `claghrab` integrated it into the Users and Departments directories. The module improves navigation through growing staff and department lists.

**11. Custom design system — Minor (1 pt, reusability to be validated).** CareFlow uses a consistent visual language based on shared colors, typography (Literata and Nunito Sans), Material Symbols icons, common styles and reusable React components. The candidate component inventory for the required minimum of ten is:

| Component | Purpose |
| --- | --- |
| `Sidebar` | Shared application navigation |
| `Topbar` | Common page header and navigation controls |
| `StatCard` | Consistent presentation of operational metrics |
| `Notifications` | Notification inbox and unread indicators |
| `LogoutButton` | Reusable logout control |
| `StaffSelector` | Staff selection for administrative operations |
| `WorkflowForm` | Shared workflow form controls |
| `TaskBlockers` | Blocker presentation and controls |
| `ReassignTaskForm` | Task reassignment interface |
| `Pagination` | Shared page navigation |

These components reduce duplication and promote visual consistency. The team must demonstrate actual reuse and the shared color, typography and icon system to establish the full module requirement. The inventory is a candidate list, not a verified count of qualifying components.

**12. Complete notification system — Minor (1 pt, coverage to be verified).** The collaboration backend persists notifications for supported events and delivers live updates through authenticated WebSockets. The frontend provides a personal notification list, unread counts, read-state management and reconnection behavior. Administrative integrations include registration requests, department creation, membership addition and removal, and administrator transfer. These demonstrate creation, update and deletion events within administration; the workflow also produces notifications for supported operations. Before claiming this point, the team must confirm that all creation, update and deletion actions required by the subject are covered, including across the workflow and administrative features.

### Evaluation boundaries

- The current department detail API is read-only; department editing/deletion is not counted as a complete organization-system Major module.
- The proposed custom modules must be accepted as distinct, substantial functionality by the evaluator.
- No additional module points are claimed for standard user management requiring friends/avatar features or full multi-format import/export.
- CareFlow is an educational application. Use fictional patient data and do not treat it as a certified clinical system.

## Individual Contributions

### sjouan — Product Owner, Workflow, Collaboration and Analytics

As Product Owner, responsible for the product vision, feature prioritization and acceptance.

- Implemented the `workflow` backend application: Case, Task and Blocker models, serializers, views, REST routes and service-layer business rules.
- Built case creation with the first task, status transitions, cross-department assignment and reassignment, cancellations, blocker reporting/resolution and closure checks.
- Implemented the `collaboration` backend application for persistent case comments and notifications, event-to-message handling, notification REST endpoints and WebSocket delivery.
- Developed the `analytics` backend application: scoped query logic, dashboard/case/task summaries, date and department filtering, waiting-time and bottleneck calculations, CSV export and real-time analytics notifications.
- Developed the Analytics page, interactive charts, filter controls, live refresh/reconnection and export functionality; integrated shared notification UI.
- Wrote and updated the Privacy Policy page.

**Technical challenges and solutions:** Concurrent task changes can leave state inconsistent if eligibility changes between validation and saving; workflow services use atomic transactions, consistent case/task locking and assignee revalidation. Notifications and analytics should not reflect uncommitted data, so WebSocket broadcasts happen after transaction commit. To show accurate metrics for different users, analytics queries apply backend-defined scope and validate filters; the UI refetches scoped results after live events and ignores stale responses when filters change.

### claghrab — Project Manager, Accounts, Organizations and Access Control

As Project Manager, responsible for team coordination, planning and tracking progress.

- Implemented the custom email-based user model, registration, login/logout, session authentication, CSRF protection, password validation and staff registration approval/rejection.
- Implemented the staff directory, staff details, administrative editing, account activation/deactivation and controlled permanent deletion, including a separate deletion eligibility endpoint.
- Designed centralized authorization helpers for accounts, departments and object-level workflow access, with permission checks for collaboration and analytics integration.
- Implemented department and role models, membership relationships, department creation, staff addition/removal and administrator transfer. Preserved the distinction between a staff member's clinical profession and their role within a department.
- Built the Users and Departments frontend pages and management components, including pending registration reviews, staff details, editing/deletion controls and department staff operations, and integrated them with the REST API. Added name sorting and pagination to the directories, implemented the reusable StaffSelector and LogoutButton components, and integrated scoped analytics requests for administrative views.
- Integrated account and department events with the collaboration notification system.

**Technical challenges and solutions:**

- **Clinical profession and departmental authority:** A Doctor or Nurse can become the Administrator of one department while retaining their clinical profession. Separate user profession and department membership role fields allow administrative responsibilities to change without changing the user's underlying clinical identity.
- **Concurrent approval and rejection:** Two administrators may attempt conflicting decisions on the same pending account. Atomic transactions, row locking and validation of the current registration state prevent both operations from succeeding on stale data. Rejected pending registrations are removed so the same email can be used to register again.
- **Safe account deletion:** Users may be referenced by historical cases, tasks or blockers. Backend authorization and protected database relationships prevent unsupported deletions. The eligibility endpoint gives the frontend an early blocking reason, while the DELETE endpoint independently revalidates eligibility before performing the deletion, protecting against changes between the initial check and actual use.
- **Concurrent administrative changes:** Staff and membership operations use transactions and consistent lock ordering where needed to protect data integrity and reduce the risk of race conditions and deadlocks.
- **Department scoped access:** Centralized permission helpers distinguish the global authority of the Superuser from the authority granted through department memberships. Case-insensitive department-name uniqueness is enforced at the database level and translated into API validation errors.
- **Initial administrator setup:** An idempotent management command creates the initial Superuser using configured deployment credentials on an empty database. Restarts preserve an existing usable Superuser without creating duplicate accounts or automatically promoting regular staff.

### lzari — Frontend Development and User Interface

- Designed and implemented the React application structure, shared navigation and routing.
- Developed the Login, Registration, Dashboard, Cases, Create Case, My Tasks and Terms of Service pages.
- Integrated REST APIs for authentication, workflows, dashboard metrics and notifications.
- Implemented interactive case and task forms, case comments, blocker controls, search and status filtering.
- Developed reusable navigation, statistical cards, notification panels, shared workflow forms and the Pagination component.
- Maintained a consistent visual identity through shared styling and reusable interface components.
- Implemented form validation, loading and error states, session-aware routing and redirects, and the Not Found page.
- Integrated real-time notification updates with the persistent notification interface.

**Technical challenges and solutions:**

- **API integration:** Maintained consistency between frontend interfaces and changing backend API contracts through dedicated API modules and consistent response handling.
- **Component reusability:** Used shared navigation, forms and presentation components to reduce duplication and maintain visual consistency across pages.
- **Session management:** Used session-aware routing and redirects to guide users according to their authentication state, while leaving authorization enforcement to the backend.
- **Real-time notifications:** Used WebSocket signals to refresh the persistent notification list and reconnect after network interruptions.
- **User experience:** Provided interactive forms, validation feedback, loading states and error handling for asynchronous operations.

### ael-mans — Technical Lead, Architecture, DevOps and Security

- Designed the architecture, isolated multi-network Docker topology and infrastructure stack; coordinated frontend, backend and infrastructure integration and reviewed critical changes.
- Implemented Docker Compose, Makefile deployment, environment validation, TLS certificate generation and multi-stage container builds.
- Built the rootless Nginx HTTPS edge, static frontend delivery, API/WebSocket proxying, security headers, login rate limiting and custom ModSecurity/OWASP CRS rules.
- Implemented Vault initialization, unsealing, encrypted storage, scoped policies, token rotation and the backend secret-loading wrapper.
- Built Prometheus scrape configuration, Grafana provisioned datasources and dashboards, Discord contact points and alert rules.

**Technical challenges and solutions:**

- **WAF false positives:** Some legitimate clinical terms triggered strict command-injection rules. Narrow field-specific exclusions were added for noisy higher-paranoia rules while retaining baseline protections.
- **Nginx headers and upstream restarts:** Static-route header inheritance and changing container IPs caused issues. Security headers were applied consistently and upstream resolution uses Docker DNS.
- **Vault startup and credential access:** Startup ordering and token rotation were handled through explicit readiness, write-before-revoke rotation and scoped secret-file access for services.
- **Monitoring staleness:** Prometheus lookback behavior could delay service-down detection. Metric-freshness queries and zero fallbacks improve dashboard and alert behavior.

## Testing and Evaluation

During development, backend regression suites covered authentication, registration decisions, user and department management, database constraints, permissions, concurrency and administrator initialization. These account and organization test files were selected for final repository cleanup; the historical test coverage should not be mistaken for a test suite available in the submission.

Frontend API tests and a browser-regression guide were also developed. If the frontend test files remain in the submitted checkout, run the API tests on a machine with Node.js and npm:

```bash
cd frontend
npm test
```

The browser-regression guide at `docs/auth-testing.md`, if retained, describes an earlier development snapshot. The current Docker launch instructions take precedence.

### Evaluation checklist

1. Launch the stack from the documented configuration and verify service health.
2. Sign in as the initial Superuser, create departments and appoint administrators.
3. Register staff, approve or reject pending registrations and verify access with different roles.
4. Demonstrate user editing, activation/deactivation, deletion eligibility, department memberships and administrator transfer, including rejected unauthorized actions.
5. Demonstrate directory search, filtering, sorting and pagination and shared UI components.
6. Create a case, assign work across departments, report and resolve blockers, complete tasks and close the case when eligible.
7. Use separate authenticated browser sessions to demonstrate notifications, persistent read state, reconnect behavior and live analytics updates. Verify the required creation, update and deletion coverage.
8. Filter analytics by date and department, switch chart segments and export CSV.
9. Verify logout, secure session and CSRF cookies, Privacy Policy and Terms of Service links.
10. Inspect infrastructure health and Grafana dashboards; demonstrate an alert in a controlled environment.
11. Check the browser console, invalid inputs, interrupted requests and conflicting administrative actions.

The final submission should be validated against the actual running stack. This checklist describes recommended verification, not a claim that every check has already passed.

## Resources

### Documentation and references

- [Django documentation](https://docs.djangoproject.com/ "Django documentation")
- [Django REST Framework](https://www.django-rest-framework.org/ "Django REST Framework")
- [Django Channels](https://channels.readthedocs.io/ "Django Channels")
- [PostgreSQL documentation](https://www.postgresql.org/docs/ "PostgreSQL documentation")
- [Redis documentation](https://redis.io/docs/ "Redis documentation")
- [React documentation](https://react.dev/ "React documentation")
- [React Router documentation](https://reactrouter.com/ "React Router documentation")
- [Vite documentation](https://vite.dev/ "Vite documentation")
- [Docker Compose documentation](https://docs.docker.com/compose/ "Docker Compose documentation")
- [Nginx documentation](https://nginx.org/en/docs/ "Nginx documentation")
- [OWASP ModSecurity Core Rule Set documentation](https://coreruleset.org/docs/ "OWASP ModSecurity Core Rule Set documentation")
- [HashiCorp Vault documentation](https://developer.hashicorp.com/vault/docs "HashiCorp Vault documentation")
- [Prometheus documentation](https://prometheus.io/docs/ "Prometheus documentation")
- [Grafana documentation](https://grafana.com/docs/ "Grafana documentation")

### AI Usage

**sjouan — Workflow, Collaboration and Analytics**

I used AI (ChatGPT) as a learning, development and testing assistant throughout the project. Its main purpose was to help me understand the concepts behind the technologies and features I implemented, rather than simply obtain code.

- **Learning:** Studied Django, Django REST Framework, the Django ORM, PostgreSQL, Redis, Django Channels, ASGI and WebSockets, including how these components communicate in the application.
- **Backend development:** Discussed API design, database relationships, permission checks, transactions, workflow state transitions, real-time notifications and analytics calculations. AI helped me break down complex problems and evaluate implementation approaches for the workflow, collaboration and analytics applications.
- **Backend testing and debugging:** Used AI to help design test cases, identify edge cases, interpret API responses and error logs, troubleshoot backend issues and review potential fixes. This included testing workflow operations, access restrictions, notification delivery and analytics behavior.

The emphasis was on understanding how and why each component works, critically reviewing AI suggestions and verifying behavior through testing.

**claghrab — Accounts, Organizations and Access Control**

I used AI as a learning resource throughout the project to strengthen my understanding of backend development and the technologies used in CareFlow. It helped me explore Django, Django REST Framework, the Django ORM and PostgreSQL, as well as concepts related to authentication, authorization, database relationships and transaction management.

My focus was on building a solid technical foundation and understanding the reasoning behind architectural and security decisions.

**ael-mans — Infrastructure, DevOps and Security**

AI assistance was used in the infrastructure and security work to understand Vault storage and policies, ModSecurity CRS paranoia levels, PromQL metric freshness, and Grafana provisioning; to discuss architectural trade-offs; and to troubleshoot WAF false positives, header inheritance, and monitoring staleness. The DevOps author reports reviewing and testing the resulting configuration against the running stack.

**lzari — Frontend Development and User Interface**

I used AI as a learning and development resource to strengthen my understanding of frontend development and the technologies used in CareFlow. It helped me explore React, JavaScript, component architecture, state management, routing, REST API integration and WebSocket communication.

AI also supported my understanding of reusable components, asynchronous data fetching, form validation, error handling and consistent interface design. My focus was on understanding the technical decisions behind the frontend and developing a maintainable and coherent user interface.

**Project documentation and review**

AI also assisted with repository review, targeted testing and debugging, code cleanup, technical documentation and preparation of this README. The README consolidates the project subject, repository information and team contribution descriptions. The team remains responsible for reviewing the documentation and demonstrating understanding of its implementation.
