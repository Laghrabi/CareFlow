from workflow.models import Case, Task, Blocker
from accounts.models import User
from organizations.models import Department, DepartmentMembership
from django.utils import timezone
from django.db.models import Q
from accounts.permissions import can_view_hospital_analytics , can_view_department_analytics


def get_analytics_scope(user):

    if can_view_hospital_analytics(user):
        tasks = Task.objects.all()
        cases = Case.objects.all()
        departments = Department.objects.filter(is_active=True)
        
    else :
        department_ids = DepartmentMembership.objects.filter(user=user).values_list("department_id", flat=True)
        departments = Department.objects.filter(id__in=department_ids,is_active=True)
        allowed_department_ids = [department.id for department in departments if can_view_department_analytics(user, department)]
        #here i check the allowed department in the all department the user belong to 
        departments = departments.filter(id__in=allowed_department_ids,is_active=True)
        tasks = Task.objects.filter(assigned_department_id__in=allowed_department_ids)
        cases = Case.objects.filter(lead_department_id__in=allowed_department_ids)
    return cases, tasks, departments


def get_analytics_summary(user, department_id=None, start_date=None, end_date=None):

    cases, tasks, _ = get_analytics_scope(user)

    if department_id is not None:
        cases = cases.filter(lead_department_id=department_id)
        tasks = tasks.filter(assigned_department_id=department_id)

    blockers = Blocker.objects.filter(task__in=tasks)

    if start_date is not None:
        cases = cases.filter(created_at__date__gte=start_date)
        tasks = tasks.filter(created_at__date__gte=start_date)
        blockers = blockers.filter(reported_at__date__gte=start_date)

    if end_date is not None:
        cases = cases.filter(created_at__date__lte=end_date)
        tasks = tasks.filter(created_at__date__lte=end_date)
        blockers = blockers.filter(reported_at__date__lte=end_date)

    total_cases = cases.count()
    closed_cases = cases.filter(status=Case.Status.CLOSED).count()
    active_tasks = tasks.filter(status__in=Task.ACTIVE_STATUSES).count()
    open_blockers = blockers.filter(status=Blocker.Status.OPEN).count()

    if total_cases > 0:
        closure_rate = round((closed_cases / total_cases) * 100, 2)
    else:
        closure_rate = 0.0

    summary = {
        "total_cases": total_cases,
        "closed_cases": closed_cases,
        "active_tasks": active_tasks,
        "open_blockers": open_blockers,
        "closure_rate": closure_rate
    }

    summary.update(get_waiting_time_metrics(department_id=department_id, tasks=tasks))
    summary.update(get_department_bottlenecks(department_id=department_id, tasks=tasks))

    return summary


def get_staff_summary():
    active_approved_staff = User.objects.filter(
        is_active=True,
        approval_status="approved"
    ).count()

    return {
        "active_approved_staff": active_approved_staff
    }


def get_departments_summary():
    total_departments = Department.objects.count()
    active_departments = Department.objects.filter(
        is_active=True
    ).count()

    if total_departments > 0:
        active_percentage = round(
            (active_departments / total_departments) * 100, 2
        )
    else:
        active_percentage = 0.0

    unassigned_staff = User.objects.filter(
        is_active=True,
        approval_status="approved",
        departmentmembership__isnull=True
    ).count()

    return {
        "total_departments": total_departments,
        "active_departments": active_departments,
        "active_percentage": active_percentage,
        "unassigned_staff": unassigned_staff
    }


def get_department_metrics(department_id):
    assigned_staff = DepartmentMembership.objects.filter(
        department_id=department_id,
        user__approval_status="approved"
    ).count()

    active_tasks = Task.objects.filter(
        assigned_department_id=department_id,
        status__in=Task.ACTIVE_STATUSES
    ).count()

    open_cases = Case.objects.filter(
        lead_department_id=department_id,
        status=Case.Status.OPEN
    ).count()

    return {
        "department_id": department_id,
        "assigned_staff": assigned_staff,
        "active_tasks": active_tasks,
        "open_cases": open_cases
    }


def get_dashboard_summary(user):
    
    cases, tasks, departments = get_analytics_scope(user)
        
    active_cases = cases.filter(status=Case.Status.OPEN).count()
    pending_tasks = tasks.filter(status__in=[Task.Status.ASSIGNED,Task.Status.IN_PROGRESS]).count()
    today = timezone.localdate()
    completed_tasks_today = tasks.filter(completed_at__date=today,status=Task.Status.COMPLETED).count()
    blocked_or_overdue = tasks.filter(Q(status=Task.Status.BLOCKED)|(Q(status__in=[Task.Status.ASSIGNED,Task.Status.IN_PROGRESS])& Q(due_at__lt=timezone.now()))).count()
    
    summary ={
        "active_cases": active_cases,
        "pending_tasks": pending_tasks,
        "completed_today": completed_tasks_today,
        "blocked_or_overdue": blocked_or_overdue
    }

    summary["attention_tasks"] = get_attention_tasks(tasks, user)
    summary["assigned_tasks"] = get_assigned_tasks(user, tasks)
    summary["department_workload"] = get_department_workload(departments, tasks)
    return summary

def get_waiting_time_metrics(department_id=None, tasks=None):

    # When called from get_analytics_summary(), tasks already
    # contains the selected department and date filters.
    if tasks is None:
        tasks = Task.objects.all()

        if department_id is not None:
            tasks = tasks.filter(assigned_department_id=department_id)

    tasks = tasks.filter(started_at__isnull=False)

    total_waiting_hours = 0.0
    total_started_tasks = 0

    for task in tasks:
        waiting = task.started_at - task.created_at
        total_waiting_hours += waiting.total_seconds() / 3600
        total_started_tasks += 1

    if total_started_tasks > 0:
        average_waiting_hours = round(total_waiting_hours / total_started_tasks, 2)
    else:
        average_waiting_hours = 0.0

    return {
        "average_waiting_hours": average_waiting_hours
    }


def get_department_bottlenecks(department_id=None, tasks=None):

    if tasks is None:
        tasks = Task.objects.all()

        if department_id is not None:
            tasks = tasks.filter(assigned_department_id=department_id)

    now = timezone.now()

    blocked_tasks = tasks.filter(
        status=Task.Status.BLOCKED
    ).count()

    blocked_or_overdue = tasks.filter(
        Q(status=Task.Status.BLOCKED)
        |
        (
            Q(status__in=[
                Task.Status.ASSIGNED,
                Task.Status.IN_PROGRESS
            ])
            &
            Q(due_at__lt=now)
        )
    ).count()

    overdue_tasks = tasks.filter(status__in=Task.ACTIVE_STATUSES,due_at__lt=now).count()

    return {
        "department_id": department_id,
        "blocked_tasks": blocked_tasks,
        "overdue_tasks": overdue_tasks,
        "blocked_or_overdue": blocked_or_overdue
    }
    

def get_attention_tasks(tasks, user):
    if not can_view_hospital_analytics(user):
        tasks = tasks.filter(current_assignee=user)
        
    tasks = tasks.filter(status__in=Task.ACTIVE_STATUSES)
    tasks = tasks.filter(Q(case__priority__in=["high", "urgent"]) | Q(status=Task.Status.BLOCKED) | Q(due_at__lt=timezone.now()))
    tasks = tasks.order_by("due_at")[:5]
    return list(tasks.values(
        "id",
        "title",
        "status",
        "due_at",
        "case__priority"
    ))

def get_assigned_tasks(user, tasks):
    tasks = tasks.filter(original_assigner=user, status__in=Task.ACTIVE_STATUSES)
    tasks = tasks.order_by("-created_at")[:5]
    
    return list(tasks.values(
        "id",
        "title",
        "status",
        "due_at",
        "current_assignee_id"
    ))
    
def get_department_workload(departments, tasks):
    workload = []

    for department in departments:
        department_tasks = tasks.filter(assigned_department_id=department.id, status__in=Task.ACTIVE_STATUSES).count()
        workload.append({
            "department_id": department.id,
            "name": department.name,
            "active_tasks": department_tasks
            })

    return workload


def get_cases_overview(user):

    cases, _, _ = get_analytics_scope(user)

    today = timezone.localdate()

    cases_created_today = cases.filter(created_at__date=today).count()
    open_cases = cases.filter(status=Case.Status.OPEN).count()
    blocked_cases = cases.filter(status=Case.Status.OPEN,tasks__status=Task.Status.BLOCKED).distinct().count()
    closed_cases = cases.filter(status=Case.Status.CLOSED).count()

    return {
        "cases_created_today": cases_created_today,
        "open_cases": open_cases,
        "blocked_cases": blocked_cases,
        "closed_cases": closed_cases
    }


def get_my_tasks_overview(user):

    tasks = Task.objects.filter(current_assignee=user)

    today = timezone.localdate()

    due_today = tasks.filter(due_at__date=today,status__in=Task.ACTIVE_STATUSES).count()
    in_progress = tasks.filter(status=Task.Status.IN_PROGRESS).count()
    blocked_tasks = tasks.filter(status=Task.Status.BLOCKED).count()
    completed_today = tasks.filter(status=Task.Status.COMPLETED,completed_at__date=today).count()

    return {
        "due_today": due_today,
        "in_progress": in_progress,
        "blocked_tasks": blocked_tasks,
        "completed_today": completed_today
    }
