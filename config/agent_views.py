"""Session-authenticated Django-template views for the agent workspace."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import OffboardingTicketTransfer, User
from apps.audit.services import record_audit_event
from apps.conversations.models import Conversation
from apps.conversations.services.handover_service import (
    ConversationHandoverError, create_human_reply, take_over_conversation,
)
from apps.support.models import Ticket, TicketAssignment, TicketEscalation
from apps.support.services import TicketClaimError, claim_escalated_ticket


def _active_agent(user):
    return bool(user.is_authenticated and user.is_active
                and user.status == User.Status.ACTIVE
                and user.email_verified
                and user.role == User.Role.AGENT)


def _agent_required(view):
    @login_required(login_url="staff-login")
    def wrapped(request, *args, **kwargs):
        if not _active_agent(request.user):
            from django.http import HttpResponseForbidden
            return HttpResponseForbidden("Active agent access is required.")
        return view(request, *args, **kwargs)
    return wrapped


def _assigned_tickets(agent):
    return (Ticket.objects.filter(
        assignments__agent=agent,
        assignments__unassigned_at__isnull=True,
    ).select_related("customer").distinct().order_by("-updated_at"))


@_agent_required
def agent_dashboard(request):
    assigned = _assigned_tickets(request.user)
    # Include tickets with no assignment or historical assignments but no current owner.
    admin_queued_ticket_ids = OffboardingTicketTransfer.objects.filter(
        status=OffboardingTicketTransfer.Status.ADMIN_QUEUE
    ).values("ticket_id")
    queue = Ticket.objects.filter(status=Ticket.Status.ESCALATED).exclude(
        pk__in=admin_queued_ticket_ids
    ).annotate(
        active_assignments=Count(
            "assignments",
            filter=Q(assignments__unassigned_at__isnull=True),
        )
    ).filter(active_assignments=0)
    counts = {
        "assigned": assigned.exclude(status__in=[Ticket.Status.RESOLVED, Ticket.Status.CLOSED]).count(),
        "in_progress": assigned.filter(status=Ticket.Status.IN_PROGRESS).count(),
        "waiting": assigned.filter(status=Ticket.Status.WAITING_FOR_CUSTOMER).count(),
        "resolved": assigned.filter(status=Ticket.Status.RESOLVED).count(),
        "queue": queue.count(),
    }
    return render(request, "agents/dashboard.html", {
        "counts": counts,
        "recent_tickets": assigned[:8],
        "queue_preview": queue.select_related("customer")[:5],
    })


@_agent_required
def agent_queue(request):
    admin_queued_ticket_ids = OffboardingTicketTransfer.objects.filter(
        status=OffboardingTicketTransfer.Status.ADMIN_QUEUE
    ).values("ticket_id")
    tickets = Ticket.objects.filter(status=Ticket.Status.ESCALATED).exclude(
        pk__in=admin_queued_ticket_ids
    ).annotate(
        active_assignments=Count("assignments", filter=Q(assignments__unassigned_at__isnull=True))
    ).filter(active_assignments=0).select_related("customer").order_by("-updated_at")
    return render(request, "agents/ticket_list.html", {
        "tickets": tickets, "page_title": "Unassigned escalations",
        "empty_message": "There are no unassigned escalated tickets.", "show_claim": True,
    })


@_agent_required
def agent_my_tickets(request):
    tickets = _assigned_tickets(request.user)
    status_filter = request.GET.get("status", "")
    if status_filter in dict(Ticket.Status.choices):
        tickets = tickets.filter(status=status_filter)
    return render(request, "agents/ticket_list.html", {
        "tickets": tickets, "page_title": "My tickets",
        "empty_message": "You have no tickets matching this filter.",
        "show_claim": False, "status_choices": Ticket.Status.choices,
        "selected_status": status_filter,
    })


@_agent_required
def agent_ticket_detail(request, ticket_id):
    ticket = get_object_or_404(_assigned_tickets(request.user), pk=ticket_id)
    conversation = Conversation.objects.filter(ticket=ticket).first()
    messages_qs = conversation.messages.select_related("sender_user").order_by("created_at") if conversation else []
    escalations = TicketEscalation.objects.filter(ticket=ticket).select_related("escalated_by").order_by("-created_at")
    return render(request, "agents/ticket_detail.html", {
        "ticket": ticket, "conversation": conversation,
        "conversation_messages": messages_qs, "escalations": escalations,
        "status_choices": [choice for choice in Ticket.Status.choices if choice[0] not in (Ticket.Status.OPEN, Ticket.Status.ESCALATED, Ticket.Status.CLOSED)],
        "priority_choices": Ticket.Priority.choices,
    })


@_agent_required
@require_POST
def agent_claim_ticket(request, ticket_id):
    try:
        claim_escalated_ticket(ticket_id=ticket_id, agent=request.user)
        messages.success(request, "Ticket successfully claimed and added to your workload.")
    except TicketClaimError as exc:
        messages.error(request, str(exc))
    return redirect("agent-queue")


@_agent_required
@require_POST
def agent_update_ticket(request, ticket_id):
    ticket = get_object_or_404(_assigned_tickets(request.user), pk=ticket_id)
    allowed_statuses = {Ticket.Status.IN_PROGRESS, Ticket.Status.WAITING_FOR_CUSTOMER, Ticket.Status.RESOLVED}
    new_status = request.POST.get("status")
    new_priority = request.POST.get("priority")
    updates = []
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        if new_status in allowed_statuses and ticket.status not in (Ticket.Status.CLOSED, Ticket.Status.RESOLVED):
            ticket.status = new_status
            updates.append("status")
            if new_status == Ticket.Status.RESOLVED:
                ticket.resolved_at = timezone.now()
                updates.append("resolved_at")
                conversation = Conversation.objects.filter(ticket=ticket).first()
                if conversation and conversation.status != Conversation.Status.CLOSED:
                    conversation.status = Conversation.Status.RESOLVED
                    conversation.ended_at = timezone.now()
                    conversation.save(update_fields=["status", "ended_at", "updated_at"])
        if new_priority in dict(Ticket.Priority.choices):
            ticket.priority = new_priority
            updates.append("priority")
        if updates:
            ticket.save(update_fields=list(set(updates + ["updated_at"])))
            record_audit_event(actor=request.user, action="AGENT_TICKET_UPDATED", entity=ticket,
                               metadata={"updated_fields": updates})
    messages.success(request, "Ticket updated.") if updates else messages.error(request, "No valid ticket changes were submitted.")
    return redirect("agent-ticket-detail", ticket_id=ticket.pk)


@_agent_required
@require_POST
def agent_takeover(request, conversation_id):
    conversation = get_object_or_404(Conversation, pk=conversation_id)
    ticket = conversation.ticket
    if not ticket or not _assigned_tickets(request.user).filter(pk=ticket.pk).exists():
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("This conversation is not assigned to you.")
    try:
        take_over_conversation(conversation_id=conversation_id, actor=request.user)
        messages.success(request, "Conversation is now under human-agent handling.")
    except ConversationHandoverError as exc:
        messages.error(request, str(exc))
    return redirect("agent-ticket-detail", ticket_id=ticket.pk)


@_agent_required
@require_POST
def agent_reply(request, conversation_id):
    conversation = get_object_or_404(Conversation, pk=conversation_id)
    ticket = conversation.ticket
    if not ticket or not _assigned_tickets(request.user).filter(pk=ticket.pk).exists():
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("This conversation is not assigned to you.")
    try:
        create_human_reply(conversation_id=conversation_id, actor=request.user,
                           content=request.POST.get("content", ""))
        messages.success(request, "Your reply has been recorded.")
    except ConversationHandoverError as exc:
        messages.error(request, str(exc))
    return redirect("agent-ticket-detail", ticket_id=ticket.pk)
