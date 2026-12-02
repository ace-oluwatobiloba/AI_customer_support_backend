"""Transactional employee offboarding with hybrid reassignment and admin approval."""
from datetime import date

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    EmployeeOffboarding, OffboardingTicketTransfer, User,
)
from apps.audit.services import record_audit_event
from apps.support.models import Ticket, TicketAssignment


class EmployeeOffboardingError(Exception):
    """Raised when an employee lifecycle operation is invalid."""


ACTIVE_TICKET_STATUSES = (
    Ticket.Status.OPEN, Ticket.Status.IN_PROGRESS,
    Ticket.Status.WAITING_FOR_CUSTOMER, Ticket.Status.ESCALATED,
)


def _require_admin(user):
    if not (
        user and user.is_authenticated and user.is_active
        and user.status == User.Status.ACTIVE and user.role == User.Role.ADMIN
    ):
        raise EmployeeOffboardingError("Active administrator access is required.")


def _revoke_database_sessions(user):
    """Delete matching Django database sessions; password invalidation covers other backends."""
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        try:
            if str(session.get_decoded().get("_auth_user_id")) == str(user.pk):
                session.delete()
        except (ValueError, TypeError):
            continue


@transaction.atomic
def initiate_employee_offboarding(*, employee, initiated_by, reason, notes,
                                  effective_date):
    _require_admin(initiated_by)
    reason = (reason or "").strip()
    if not reason:
        raise EmployeeOffboardingError("A departure reason is required.")
    try:
        parsed_date = date.fromisoformat(str(effective_date))
    except (TypeError, ValueError) as exc:
        raise EmployeeOffboardingError("A valid effective date is required.") from exc

    employee = User.objects.select_for_update().get(pk=employee.pk)
    if employee.role != User.Role.AGENT or employee.status not in (
        User.Status.ACTIVE, User.Status.SUSPENDED
    ):
        raise EmployeeOffboardingError(
            "Only active or suspended agents can enter offboarding."
        )
    if EmployeeOffboarding.objects.filter(
        employee=employee, status=EmployeeOffboarding.Status.PENDING_REVIEW
    ).exists():
        raise EmployeeOffboardingError("This employee already has pending offboarding.")

    record = EmployeeOffboarding.objects.create(
        employee=employee, initiated_by=initiated_by, reason=reason,
        notes=(notes or "").strip(), effective_date=parsed_date,
    )

    # Snapshot active workload and propose a least-loaded eligible replacement.
    agents = list(
        User.objects.select_for_update().filter(
            role=User.Role.AGENT, status=User.Status.ACTIVE, is_active=True
        ).exclude(pk=employee.pk).order_by("pk")
    )
    max_workload = getattr(settings, "SUPPORT_AGENT_MAX_ACTIVE_TICKETS", 5)
    workloads = {
        agent.pk: TicketAssignment.objects.filter(
            agent=agent, unassigned_at__isnull=True,
            ticket__status__in=ACTIVE_TICKET_STATUSES,
        ).count()
        for agent in agents
    }

    assignments = list(
        TicketAssignment.objects.select_for_update()
        .filter(
            agent=employee, unassigned_at__isnull=True,
            ticket__status__in=ACTIVE_TICKET_STATUSES,
        )
        .select_related("ticket")
        .order_by("ticket_id")
    )
    for assignment in assignments:
        candidates = [
            agent for agent in agents
            if workloads[agent.pk] < max_workload
        ]
        proposed = min(
            candidates,
            key=lambda agent: (workloads[agent.pk], agent.email),
        ) if candidates else None
        if proposed:
            workloads[proposed.pk] += 1
        OffboardingTicketTransfer.objects.create(
            offboarding=record,
            ticket=assignment.ticket,
            previous_assignment=assignment,
            proposed_agent=proposed,
            exception_reason=(
                "" if proposed else "No eligible agent has available capacity."
            ),
        )

    # Disable account and invalidate existing Django sessions. This is
    # intentionally done before any transfer can be approved.
    employee.status = User.Status.OFFBOARDING
    employee.is_active = False
    employee.set_unusable_password()
    employee.save(update_fields=["status", "is_active", "password", "updated_at"])
    _revoke_database_sessions(employee)

    record_audit_event(
        actor=initiated_by, action="EMPLOYEE_OFFBOARDING_INITIATED",
        entity=record,
        metadata={
            "employee_id": str(employee.pk),
            "tickets_to_review": len(assignments),
            "effective_date": parsed_date.isoformat(),
        },
    )
    return record


@transaction.atomic
def review_offboarding_transfer(*, transfer, reviewed_by, agent_id=None, queue_reason=""):
    _require_admin(reviewed_by)
    transfer = OffboardingTicketTransfer.objects.select_for_update().select_related(
        "offboarding", "ticket", "previous_assignment"
    ).get(pk=transfer.pk)
    record = EmployeeOffboarding.objects.select_for_update().get(
        pk=transfer.offboarding_id
    )
    if record.status != EmployeeOffboarding.Status.PENDING_REVIEW:
        raise EmployeeOffboardingError("This offboarding is no longer awaiting review.")
    if transfer.status != OffboardingTicketTransfer.Status.PENDING:
        raise EmployeeOffboardingError("This ticket disposition has already been reviewed.")

    selected_agent = None
    if agent_id:
        try:
            selected_agent = User.objects.select_for_update().get(
                pk=agent_id, role=User.Role.AGENT,
                status=User.Status.ACTIVE, is_active=True,
            )
        except User.DoesNotExist as exc:
            raise EmployeeOffboardingError("Select an eligible active replacement agent.") from exc
        if selected_agent.pk == record.employee_id:
            raise EmployeeOffboardingError("The departing employee cannot receive reassigned tickets.")

    assignment = transfer.previous_assignment
    assignment = TicketAssignment.objects.select_for_update().get(pk=assignment.pk)
    if assignment.unassigned_at is not None:
        raise EmployeeOffboardingError("The original assignment has already been changed.")

    if selected_agent:
        ticket = Ticket.objects.select_for_update().get(pk=transfer.ticket_id)
        if ticket.status not in ACTIVE_TICKET_STATUSES:
            raise EmployeeOffboardingError("Only active tickets can be reassigned.")
        max_workload = getattr(settings, "SUPPORT_AGENT_MAX_ACTIVE_TICKETS", 5)
        workload = TicketAssignment.objects.filter(
            agent=selected_agent, unassigned_at__isnull=True,
            ticket__status__in=ACTIVE_TICKET_STATUSES,
        ).count()
        if max_workload < 1 or workload >= max_workload:
            raise EmployeeOffboardingError(
                "The selected agent has reached the active ticket workload limit."
            )
        assignment.unassigned_at = timezone.now()
        assignment.save(update_fields=["unassigned_at"])
        new_assignment = TicketAssignment.objects.create(
            ticket=ticket, agent=selected_agent, assigned_by=reviewed_by,
            reason=f"Approved offboarding transfer from {record.employee.email}.",
        )
        transfer.approved_agent = selected_agent
        transfer.status = OffboardingTicketTransfer.Status.APPROVED
        record_audit_event(
            actor=reviewed_by, action="OFFBOARDING_TICKET_REASSIGNED",
            entity=ticket,
            metadata={
                "offboarding_id": str(record.pk),
                "previous_agent_id": str(record.employee_id),
                "new_agent_id": str(selected_agent.pk),
                "assignment_id": str(new_assignment.pk),
            },
        )
    else:
        queue_reason = (queue_reason or "").strip()
        if not queue_reason:
            raise EmployeeOffboardingError(
                "Provide a reason for placing this ticket in the administrator queue."
            )
        # Explicitly place this ticket in the administrator-managed queue.
        assignment.unassigned_at = timezone.now()
        assignment.save(update_fields=["unassigned_at"])
        transfer.status = OffboardingTicketTransfer.Status.ADMIN_QUEUE
        transfer.approved_agent = None
        transfer.exception_reason = queue_reason

    transfer.reviewed_by = reviewed_by
    transfer.reviewed_at = timezone.now()
    transfer.save(update_fields=[
        "approved_agent", "status", "reviewed_by", "reviewed_at",
        "exception_reason",
    ])
    record_audit_event(
        actor=reviewed_by, action="OFFBOARDING_TRANSFER_REVIEWED",
        entity=transfer,
        metadata={"disposition": transfer.status,
                  "approved_agent_id": str(selected_agent.pk) if selected_agent else None},
    )
    return transfer


@transaction.atomic
def complete_employee_offboarding(*, offboarding, approved_by):
    _require_admin(approved_by)
    record = EmployeeOffboarding.objects.select_for_update().select_related(
        "employee"
    ).get(pk=offboarding.pk)
    if record.status != EmployeeOffboarding.Status.PENDING_REVIEW:
        raise EmployeeOffboardingError("This offboarding has already been completed.")
    if record.transfers.filter(status=OffboardingTicketTransfer.Status.PENDING).exists():
        raise EmployeeOffboardingError(
            "Review every outstanding ticket before completing offboarding."
        )

    employee = User.objects.select_for_update().get(pk=record.employee_id)
    employee.status = User.Status.OFFBOARDED
    employee.is_active = False
    employee.save(update_fields=["status", "is_active", "updated_at"])
    record.status = EmployeeOffboarding.Status.COMPLETED
    record.approved_by = approved_by
    record.completed_at = timezone.now()
    record.save(update_fields=["status", "approved_by", "completed_at"])
    record_audit_event(
        actor=approved_by, action="EMPLOYEE_OFFBOARDING_COMPLETED",
        entity=record,
        metadata={
            "employee_id": str(employee.pk),
            "admin_queue_tickets": record.transfers.filter(
                status=OffboardingTicketTransfer.Status.ADMIN_QUEUE
            ).count(),
        },
    )
    return record


@transaction.atomic
def resolve_admin_queue_transfer(*, transfer, assigned_to, resolved_by):
    """Assign an administrator-queued ticket and retain offboarding history."""
    _require_admin(resolved_by)

    transfer = (
        OffboardingTicketTransfer.objects.select_for_update()
        .select_related("offboarding", "ticket")
        .get(pk=transfer.pk)
    )
    if transfer.status != OffboardingTicketTransfer.Status.ADMIN_QUEUE:
        raise EmployeeOffboardingError(
            "This ticket is no longer in the administrator queue."
        )

    ticket = Ticket.objects.select_for_update().get(pk=transfer.ticket_id)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise EmployeeOffboardingError(
            "Only active tickets can be assigned from the administrator queue."
        )

    try:
        agent = User.objects.select_for_update().get(
            pk=assigned_to,
            role=User.Role.AGENT,
            status=User.Status.ACTIVE,
            is_active=True,
        )
    except User.DoesNotExist as exc:
        raise EmployeeOffboardingError(
            "Select an eligible active replacement agent."
        ) from exc

    if agent.pk == transfer.offboarding.employee_id:
        raise EmployeeOffboardingError(
            "The departing employee cannot receive the ticket."
        )

    if TicketAssignment.objects.filter(
        ticket=ticket, unassigned_at__isnull=True
    ).exists():
        raise EmployeeOffboardingError(
            "This ticket already has an active assignment. Review its assignment history."
        )

    max_workload = getattr(settings, "SUPPORT_AGENT_MAX_ACTIVE_TICKETS", 5)
    workload = TicketAssignment.objects.filter(
        agent=agent,
        unassigned_at__isnull=True,
        ticket__status__in=ACTIVE_TICKET_STATUSES,
    ).count()
    if max_workload < 1 or workload >= max_workload:
        raise EmployeeOffboardingError(
            "The selected agent has reached the active ticket workload limit."
        )

    from apps.support.services import TicketAssignmentError, assign_ticket
    try:
        assignment = assign_ticket(
            ticket_id=ticket.pk,
            agent_id=agent.pk,
            assigned_by=resolved_by,
            reason=f"Administrator queue resolution for offboarding {transfer.offboarding_id}.",
            allow_admin_queue=True,
        )
    except TicketAssignmentError as exc:
        raise EmployeeOffboardingError(str(exc)) from exc

    transfer.status = OffboardingTicketTransfer.Status.APPROVED
    transfer.approved_agent = agent
    transfer.reviewed_by = resolved_by
    transfer.reviewed_at = timezone.now()
    transfer.save(update_fields=["status", "approved_agent", "reviewed_by", "reviewed_at"])

    record_audit_event(
        actor=resolved_by,
        action="OFFBOARDING_ADMIN_QUEUE_RESOLVED",
        entity=transfer,
        metadata={
            "ticket_id": str(ticket.pk),
            "ticket_number": ticket.ticket_number,
            "offboarding_id": str(transfer.offboarding_id),
            "assigned_agent_id": str(agent.pk),
            "assignment_id": str(assignment.pk),
            "original_queue_reason": transfer.exception_reason,
        },
    )
    return assignment
