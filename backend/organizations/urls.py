from django.urls import path

from .views import (
    DepartmentListCreateView,
    DepartmentDetailView,
    DepartmentMembershipListCreateView,
    DepartmentMembershipDetailView,
    RoleListCreateView,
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
        RoleListCreateView.as_view(),
        name="role-list-create"
    ),

    path(
        "departments/<int:department_id>/transfer-administrator/",
        TransferDepartmentAdministratorView.as_view(),
        name="transfer-department-administrator"
    ),
]
