from accounts.permissions  import (
    can_create_task , 
    can_create_case, 
    can_update_case, 
    can_close_case,
    can_start_task,
    can_complete_task,
    can_update_task,
    can_cancel_task,
    can_reassign_task,
    can_exceptionally_reassign_task,
    can_exceptionally_cancel_task,
    can_report_blocker,
    can_view_task,
    can_view_blocker,
    can_resolve_blocker
)
from rest_framework.exceptions import PermissionDenied, ValidationError
from .models import Task, Case, Blocker
from django.db import transaction
from collaboration.services.events import handle_event
from django.shortcuts import get_object_or_404
from django.utils import timezone

def _get_locked_case_and_task(task_id):

    task = get_object_or_404(Task, id=task_id)

    case = get_object_or_404(Case.objects.select_for_update(),id=task.case_id)
    task = get_object_or_404(Task.objects.select_for_update(), id=task_id, case=case)

    return case, task


@transaction.atomic
def create_task(user, data):

    case =  Case.objects.select_for_update().get(id=data["case"].id)
    if not can_create_task(user,case, data["current_assignee"], data["assigned_department"]):
        raise PermissionDenied("You cannot create this task.")
    created_task = Task.objects.create(
        case=case,
        title=data["title"],
        description=data.get("description", ""),
        current_assignee=data["current_assignee"],
        assigned_department=data["assigned_department"],
        due_at=data.get("due_at", None),
        original_assigner=user,
        status=Task.Status.ASSIGNED,
    )
    handle_event(
        event_type="task.assigned", 
        recipient=created_task.current_assignee, 
        task_id=created_task.id, 
        case_id=created_task.case_id, 
        )
    return created_task


@transaction.atomic
def create_case(user, data):
    if not can_create_case(user, data["lead_department"]):
        raise PermissionDenied("You cannot create a case in this department.")
    first_task_data = data["first_task"].copy()
    created_case = Case.objects.create(
        patient_full_name=data["patient_full_name"],
        date_of_birth=data["date_of_birth"],
        cni=data["cni"],
        gender=data["gender"],
        title=data["title"],
        initial_note=data.get("initial_note", ""),
        priority=data.get("priority", "medium"),
        lead_department=data["lead_department"],
        created_by=user,
        status=Case.Status.OPEN,
    )
    first_task_data["case"] = created_case
    create_task(user, first_task_data)
    return created_case


@transaction.atomic
def update_case(user, case_id, data):
    case = get_object_or_404(Case.objects.select_for_update(),id=case_id)
    if not can_update_case(user, case):
        raise PermissionDenied("You cannot update the case.")
    # if "lead_department" in data:
    #     if data["lead_department"].id != case.lead_department_id:
    #         if not can_manage_department(user, case.lead_department_id):
    #             raise PermissionDenied("You cannot change the lead department.")
    for field, value in data.items():
        setattr(case, field, value)
        
    case.save()
    return case

@transaction.atomic
def close_case(user, case_id):

    case = get_object_or_404(Case.objects.select_for_update(),id=case_id)

    if not can_close_case(user, case):
        raise PermissionDenied("You cannot close the case.")
    case.status = Case.Status.CLOSED
    case.closed_by = user
    case.completed_at = timezone.now()

    case.save()
    return case

@transaction.atomic
def start_task(user, task_id):

    _, task = _get_locked_case_and_task(task_id)

    if not can_start_task(user, task):
        raise PermissionDenied("You cannot start the task.")
    
    task.status = Task.Status.IN_PROGRESS
    task.started_at = timezone.now()

    task.save()
    return task


@transaction.atomic
def complete_task(user, task_id):

    _, task = _get_locked_case_and_task(task_id)

    if not can_complete_task(user, task):
        raise PermissionDenied("You cannot complete this task.")

    task.status = Task.Status.COMPLETED
    task.completed_at = timezone.now()

    task.save()
    return task

@transaction.atomic
def update_task(user, task_id, data):

    _, task = _get_locked_case_and_task(task_id)

    if not can_update_task(user, task):
        raise PermissionDenied("You cannot update this task.")
    
    for field, value in data.items():
        setattr(task, field, value)
        
    task.save()
    return task

@transaction.atomic
def cancel_task(user, task_id):

    _, task = _get_locked_case_and_task(task_id)

    if not can_cancel_task(user, task):
        raise PermissionDenied("You cannot cancel this task.")

    task.status = Task.Status.CANCELLED
    task.cancelled_at = timezone.now()

    task.save()
    return task

@transaction.atomic
def reassign_task(user, task_id, data):

    _, task = _get_locked_case_and_task(task_id)

    new_assignee = data["current_assignee"]
    new_department = data.get("assigned_department", task.assigned_department)

    if not can_reassign_task(user, task, new_assignee, new_department):
        raise PermissionDenied("You cannot reassign this task.")

    task.current_assignee = new_assignee
    task.assigned_department = new_department

    task.save()

    if new_assignee != user:
        handle_event(event_type="task.reassigned",recipient=new_assignee,task_id=task.id,case_id=task.case_id)

    return task



@transaction.atomic
def exceptionally_reassign_task(user, task_id, data):

    _, task = _get_locked_case_and_task(task_id)

    new_assignee = data["current_assignee"]
    new_department = data.get("assigned_department",task.assigned_department)
    reason = data["reason"]

    if not can_exceptionally_reassign_task(user,task,new_assignee,new_department,reason):
        raise PermissionDenied("You cannot exceptionally reassign this task.")

    task.current_assignee = new_assignee
    task.assigned_department = new_department

    task.save()

    if new_assignee != user:
        handle_event(event_type="task.reassigned",recipient=new_assignee,task_id=task.id,case_id=task.case_id)

    return task

@transaction.atomic
def exceptionally_cancel_task(user, task_id, data):

    _, task = _get_locked_case_and_task(task_id)

    reason = data["reason"]

    if not can_exceptionally_cancel_task(user,task,reason):
        raise PermissionDenied("You cannot exceptionally cancel this task.")

    task.status = Task.Status.CANCELLED
    task.cancelled_at = timezone.now()

    task.save()

    return task


@transaction.atomic
def report_blocker(*,user, task_id, reason, description=""):

    case, task = _get_locked_case_and_task(task_id)

    if case.status != Case.Status.OPEN:
        raise PermissionDenied("Cannot report a blocker on a closed case.")

    if not can_report_blocker(user, task):
        raise PermissionDenied("You cannot report a blocker on this task.")
    blocker = Blocker.objects.create(task=task,reason=reason,description=description,reported_by=user)

    if task.status != Task.Status.BLOCKED:
        task.previous_status = task.status
        task.status = Task.Status.BLOCKED
        task.save()

    if task.original_assigner != user:
        handle_event(
            event_type="blocker.reported",
            recipient=task.original_assigner,
            task_id=task.id,
            case_id=case.id,
            blocker_id=blocker.id
        )

    return blocker

def list_task_blockers(*, user, task_id):

    task = get_object_or_404(Task, id=task_id)

    if not can_view_task(user, task):
        raise PermissionDenied("You cannot view this task.")

    return task.blockers.all()


def get_blocker_details(*, user, blocker_id):

    blocker = get_object_or_404(Blocker, id=blocker_id)

    if not can_view_blocker(user, blocker):
        raise PermissionDenied("You cannot view this blocker.")

    return blocker


@transaction.atomic
def resolve_blocker(*, user, blocker_id):

    blocker = get_object_or_404(Blocker, id=blocker_id)
    case = get_object_or_404(Case.objects.select_for_update(),id=blocker.task.case_id)
    task = get_object_or_404(Task.objects.select_for_update(),id=blocker.task_id,case=case)

    blocker = get_object_or_404(Blocker.objects.select_for_update(),id=blocker_id,task=task)

    if case.status != Case.Status.OPEN:
        raise PermissionDenied("Cannot resolve a blocker on a closed case.")

    blocker.task = task

    if not can_resolve_blocker(user, blocker):
        raise PermissionDenied("You cannot resolve this blocker.")

    blocker.status = Blocker.Status.RESOLVED
    blocker.resolved_by = user
    blocker.resolved_at = timezone.now()
    blocker.save()

    if not task.blockers.filter(status=Blocker.Status.OPEN).exists():

        if task.previous_status not in (Task.Status.ASSIGNED,Task.Status.IN_PROGRESS):
            raise ValidationError("The task has an invalid previous status.")

        task.status = task.previous_status
        task.previous_status = None
        task.save()

    if task.original_assigner != user:
        handle_event(
            event_type="blocker.resolved",
            recipient=task.original_assigner,
            task_id=task.id,
            case_id=case.id,
            blocker_id=blocker.id
        )

    return blocker

