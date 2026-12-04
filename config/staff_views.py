"""Role-aware staff portal landing view; authentication uses JWT cookies."""
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from apps.accounts.models import User


def _is_active_staff(user):
    return bool(
        user.is_authenticated and user.is_active
        and user.status == User.Status.ACTIVE and user.email_verified
        and user.role in (User.Role.AGENT, User.Role.ADMIN)
    )


def staff_portal(request):
    if not _is_active_staff(request.user):
        return redirect("staff-login")
    if request.user.role == User.Role.AGENT:
        return redirect("agent-dashboard")
    return redirect("admin-staff-dashboard")
