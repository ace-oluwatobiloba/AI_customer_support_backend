from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.support.models import Ticket, TicketAssignment
from apps.support.services import TicketClaimError, claim_escalated_ticket

User = get_user_model()


class AgentTicketClaimTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email="claim.customer@example.com", password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )
        self.agent = User.objects.create_user(
            email="claim.agent@example.com", password="AgentPass123!",
            role=User.Role.AGENT,
        )
        self.other_agent = User.objects.create_user(
            email="claim.other@example.com", password="AgentPass123!",
            role=User.Role.AGENT,
        )
        self.ticket = Ticket.objects.create(
            ticket_number="TKT-CLAIM-0001", customer=self.customer,
            created_by=self.customer, created_source=Ticket.CreatedSource.CUSTOMER,
            title="Escalated issue", description="Needs human assistance.",
            status=Ticket.Status.ESCALATED,
        )

    def test_active_agent_can_claim_unassigned_escalation(self):
        assignment = claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.agent)
        self.assertEqual(assignment.agent, self.agent)
        self.assertEqual(assignment.assigned_by, self.agent)
        self.assertIsNone(assignment.unassigned_at)

    def test_second_agent_cannot_claim_already_claimed_ticket(self):
        claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.agent)
        with self.assertRaisesMessage(TicketClaimError, "already been assigned"):
            claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.other_agent)
        self.assertEqual(TicketAssignment.objects.filter(ticket=self.ticket, unassigned_at__isnull=True).count(), 1)

    def test_non_escalated_ticket_cannot_be_claimed(self):
        self.ticket.status = Ticket.Status.OPEN
        self.ticket.save(update_fields=["status"])
        with self.assertRaisesMessage(TicketClaimError, "Only escalated tickets"):
            claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.agent)

    def test_customer_cannot_claim_ticket(self):
        with self.assertRaisesMessage(TicketClaimError, "Only active agents"):
            claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.customer)

    @override_settings(SUPPORT_AGENT_MAX_ACTIVE_TICKETS=1)
    def test_agent_cannot_exceed_workload_limit(self):
        existing = Ticket.objects.create(
            ticket_number="TKT-CLAIM-0002", customer=self.customer,
            created_by=self.customer, created_source=Ticket.CreatedSource.CUSTOMER,
            title="Existing ticket", description="Already assigned.",
            status=Ticket.Status.IN_PROGRESS,
        )
        TicketAssignment.objects.create(ticket=existing, agent=self.agent, assigned_by=self.agent)
        with self.assertRaisesMessage(TicketClaimError, "workload limit"):
            claim_escalated_ticket(ticket_id=self.ticket.pk, agent=self.agent)
