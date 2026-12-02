from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import EmployeeOffboarding, OffboardingTicketTransfer
from apps.accounts.services.employee_offboarding import resolve_admin_queue_transfer
from apps.support.models import Ticket, TicketAssignment
from apps.support.services import (
    TicketAssignmentError,
    TicketClaimError,
    assign_ticket,
    auto_assign_ticket,
    claim_escalated_ticket,
)

User = get_user_model()


class OffboardingAdministratorQueueTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="queue.admin@example.com", password="AdminPass123!",
            role=User.Role.ADMIN, status=User.Status.ACTIVE, is_active=True,
        )
        self.departing_agent = User.objects.create_user(
            email="queue.departing@example.com", password="AgentPass123!",
            role=User.Role.AGENT, status=User.Status.OFFBOARDED, is_active=False,
        )
        self.replacement_agent = User.objects.create_user(
            email="queue.replacement@example.com", password="AgentPass123!",
            role=User.Role.AGENT, status=User.Status.ACTIVE, is_active=True,
        )
        self.customer = User.objects.create_user(
            email="queue.customer@example.com", password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )
        self.ticket = Ticket.objects.create(
            ticket_number="TKT-QUEUE-0001", customer=self.customer,
            created_by=self.customer, created_source=Ticket.CreatedSource.CUSTOMER,
            title="Queued escalation", description="Held for admin review.",
            status=Ticket.Status.ESCALATED,
        )
        self.previous_assignment = TicketAssignment.objects.create(
            ticket=self.ticket, agent=self.departing_agent,
            assigned_by=self.admin, reason="Original assignment",
            unassigned_at=timezone.now(),
        )
        self.offboarding = EmployeeOffboarding.objects.create(
            employee=self.departing_agent, initiated_by=self.admin,
            reason="Employee departure", effective_date=date.today(),
            status=EmployeeOffboarding.Status.COMPLETED,
            approved_by=self.admin, completed_at=timezone.now(),
        )
        self.transfer = OffboardingTicketTransfer.objects.create(
            offboarding=self.offboarding, ticket=self.ticket,
            previous_assignment=self.previous_assignment,
            status=OffboardingTicketTransfer.Status.ADMIN_QUEUE,
            exception_reason="No replacement capacity at offboarding.",
            reviewed_by=self.admin, reviewed_at=timezone.now(),
        )

    def test_automatic_assignment_leaves_admin_queued_ticket_untouched(self):
        self.assertIsNone(auto_assign_ticket(ticket_id=self.ticket.pk))
        self.assertFalse(
            TicketAssignment.objects.filter(
                ticket=self.ticket, unassigned_at__isnull=True
            ).exists()
        )

    def test_agent_cannot_claim_admin_queued_ticket(self):
        with self.assertRaisesMessage(TicketClaimError, "reserved for administrator"):
            claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.replacement_agent)

    def test_general_assignment_service_cannot_bypass_admin_queue(self):
        with self.assertRaisesMessage(TicketAssignmentError, "reserved for administrator"):
            assign_ticket(
                ticket_id=self.ticket.pk,
                agent_id=self.replacement_agent.pk,
                assigned_by=self.admin,
            )

    def test_administrator_can_resolve_queue_item_after_offboarding_completion(self):
        assignment = resolve_admin_queue_transfer(
            transfer=self.transfer,
            assigned_to=self.replacement_agent.pk,
            resolved_by=self.admin,
        )
        self.transfer.refresh_from_db()
        self.assertEqual(assignment.agent, self.replacement_agent)
        self.assertEqual(self.transfer.status, OffboardingTicketTransfer.Status.APPROVED)
        self.assertEqual(self.transfer.approved_agent, self.replacement_agent)
        self.assertFalse(
            OffboardingTicketTransfer.objects.filter(
                pk=self.transfer.pk,
                status=OffboardingTicketTransfer.Status.ADMIN_QUEUE,
            ).exists()
        )
