"""Route department, membership, role, and administration-transfer endpoints."""

from django.urls import path

from .views import (
    DepartmentListCreateView,
    DepartmentDetailView,
    DepartmentMembershipListCreateView,
    DepartmentMembershipDetailView,
    RoleListView,
    TransferDepartmentAdministratorView,
)

urlpatterns = [
    path(
        "departments/",
        DepartmentListCreateView.as_view(),
        name="department-list-create"
    ),

    path(
        "departments/<int:department_id>/",
        DepartmentDetailView.as_view(),
        name="department-detail"
    ),

    path(
        "memberships/",
        DepartmentMembershipListCreateView.as_view(),
        name="membership-list-create"
    ),

    path(
        "memberships/<int:membership_id>/",
        DepartmentMembershipDetailView.as_view(),
        name="membership-detail"
    ),

    path(
        "roles/",
        RoleListView.as_view(),
        name="role-list-create"
    ),

    path(
        "departments/<int:department_id>/transfer-administrator/",
        TransferDepartmentAdministratorView.as_view(),
        name="transfer-department-administrator"
    ),
]
