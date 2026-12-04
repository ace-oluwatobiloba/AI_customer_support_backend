"""Administrator-only staff workspace and employee lifecycle views."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import (
    EmployeeOffboarding, OffboardingTicketTransfer, User,
)
from apps.accounts.services.employee_offboarding import (
    EmployeeOffboardingError, initiate_employee_offboarding,
    review_offboarding_transfer, complete_employee_offboarding,
    resolve_admin_queue_transfer,
)


def _admin_required(view):
    @login_required(login_url="staff-login")
    def wrapped(request, *args, **kwargs):
        user = request.user
        if not (
            user.is_authenticated and user.is_active
            and user.status == User.Status.ACTIVE
            and user.email_verified
            and user.role == User.Role.ADMIN
        ):
            return HttpResponseForbidden("Active administrator access is required.")
        return view(request, *args, **kwargs)
    return wrapped


@_admin_required
def admin_staff_dashboard(request):
    return render(request, "staff_admin/dashboard.html", {
        "agent_count": User.objects.filter(
            role=User.Role.AGENT, status=User.Status.ACTIVE, is_active=True
        ).count(),
        "pending_offboardings": EmployeeOffboarding.objects.filter(
            status=EmployeeOffboarding.Status.PENDING_REVIEW
        ).count(),
        "admin_queue_count": OffboardingTicketTransfer.objects.filter(
            status=OffboardingTicketTransfer.Status.ADMIN_QUEUE
        ).count(),
    })


@_admin_required
def admin_employee_list(request):
    employees = User.objects.filter(role=User.Role.AGENT).select_related("agent_profile")
    pending_ids = EmployeeOffboarding.objects.filter(
        status=EmployeeOffboarding.Status.PENDING_REVIEW
    ).values_list("employee_id", flat=True)
    return render(request, "staff_admin/employees.html", {
        "employees": employees,
        "pending_employee_ids": set(pending_ids),
        "pending_offboardings": EmployeeOffboarding.objects.filter(
            status=EmployeeOffboarding.Status.PENDING_REVIEW
        ).select_related("employee"),
        "today": date.today(),
    })


@_admin_required
@require_POST
def admin_initiate_offboarding(request, user_id):
    employee = get_object_or_404(User, pk=user_id, role=User.Role.AGENT)
    try:
        initiate_employee_offboarding(
            employee=employee,
            initiated_by=request.user,
            reason=request.POST.get("reason", ""),
            notes=request.POST.get("notes", ""),
            effective_date=request.POST.get("effective_date", ""),
        )
        messages.success(
            request, "Offboarding initiated. Access is revoked; review the proposed ticket dispositions."
        )
    except EmployeeOffboardingError as exc:
        messages.error(request, str(exc))
    return redirect("admin-employees")


@_admin_required
def admin_offboarding_detail(request, offboarding_id):
    record = get_object_or_404(
        EmployeeOffboarding.objects.select_related("employee", "initiated_by"),
        pk=offboarding_id,
    )
    transfers = record.transfers.select_related(
        "ticket", "previous_assignment", "proposed_agent", "approved_agent"
    )
    eligible_agents = User.objects.filter(
        role=User.Role.AGENT, status=User.Status.ACTIVE, is_active=True
    ).exclude(pk=record.employee_id).order_by("email")
    return render(request, "staff_admin/offboarding_detail.html", {
        "record": record,
        "transfers": transfers,
        "eligible_agents": eligible_agents,
        "can_complete": not transfers.filter(
            status=OffboardingTicketTransfer.Status.PENDING
        ).exists(),
    })


@_admin_required
@require_POST
def admin_review_offboarding_transfer(request, offboarding_id, transfer_id):
    record = get_object_or_404(EmployeeOffboarding, pk=offboarding_id)
    transfer = get_object_or_404(
        OffboardingTicketTransfer, pk=transfer_id, offboarding=record
    )
    agent_id = request.POST.get("agent_id", "").strip()
    try:
        review_offboarding_transfer(
            transfer=transfer,
            reviewed_by=request.user,
            agent_id=agent_id or None,
            queue_reason=request.POST.get("queue_reason", ""),
        )
        messages.success(request, "Ticket disposition recorded.")
    except EmployeeOffboardingError as exc:
        messages.error(request, str(exc))
    return redirect("admin-offboarding-detail", offboarding_id=record.pk)


@_admin_required
@require_POST
def admin_complete_offboarding(request, offboarding_id):
    record = get_object_or_404(EmployeeOffboarding, pk=offboarding_id)
    try:
        complete_employee_offboarding(offboarding=record, approved_by=request.user)
        messages.success(request, "Employee offboarding completed.")
    except EmployeeOffboardingError as exc:
        messages.error(request, str(exc))
    return redirect("admin-offboarding-detail", offboarding_id=record.pk)


@_admin_required
def admin_ticket_queue(request):
    queued_transfers = (
        OffboardingTicketTransfer.objects.filter(
            status=OffboardingTicketTransfer.Status.ADMIN_QUEUE
        )
        .select_related(
            "ticket", "ticket__customer", "offboarding", "offboarding__employee",
            "previous_assignment", "previous_assignment__agent", "proposed_agent",
        )
        .order_by("created_at")
    )
    eligible_agents = User.objects.filter(
        role=User.Role.AGENT, status=User.Status.ACTIVE, is_active=True
    ).order_by("email")
    return render(request, "staff_admin/ticket_queue.html", {
        "queued_transfers": queued_transfers,
        "eligible_agents": eligible_agents,
    })


@_admin_required
@require_POST
def admin_resolve_ticket_queue_item(request, transfer_id):
    transfer = get_object_or_404(
        OffboardingTicketTransfer,
        pk=transfer_id,
        status=OffboardingTicketTransfer.Status.ADMIN_QUEUE,
    )
    agent_id = request.POST.get("agent_id", "").strip()
    if not agent_id:
        messages.error(request, "Select an active replacement agent.")
        return redirect("admin-ticket-queue")
    try:
        resolve_admin_queue_transfer(
            transfer=transfer, assigned_to=agent_id, resolved_by=request.user,
        )
        messages.success(request, "Queued ticket assigned successfully.")
    except EmployeeOffboardingError as exc:
        messages.error(request, str(exc))
    return redirect("admin-ticket-queue")
